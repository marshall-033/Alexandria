from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.version import (
    APP_VERSION,
    changelog_since,
    local_android_manifest,
    local_manifest,
)

_job_lock = threading.Lock()
HELPER_NAME = "alexandria-self-update"


def _uploads_job_path() -> Path:
    root = Path(settings.upload_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root / "update_job.json"


def _install_job_path() -> Path:
    install = Path(settings.install_root or "/install")
    return install / ".update_job.json"


def _job_paths() -> list[Path]:
    paths = [_uploads_job_path()]
    ip = _install_job_path()
    if ip.parent.is_dir():
        paths.append(ip)
    return paths


def _parts(v: str) -> list[int]:
    out: list[int] = []
    for p in str(v).split("."):
        try:
            out.append(int("".join(ch for ch in p if ch.isdigit()) or "0"))
        except ValueError:
            out.append(0)
    return out


def _fetch_remote() -> tuple[dict | None, str | None]:
    url = (settings.update_channel_url or "").strip()
    if not url:
        return local_manifest(), None
    headers = {"User-Agent": "ProWorks-UpdateCheck/1.0"}
    token = (settings.update_registry_token or settings.update_git_token or "").strip()
    if token:
        headers["Authorization"] = f"token {token}"
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=12) as resp:
            remote = json.loads(resp.read().decode("utf-8"))
        return remote, None
    except Exception as exc:  # noqa: BLE001
        return local_manifest(), str(exc)


def _docker_cli_ok() -> bool:
    docker_bin = _docker_bin()
    try:
        r = subprocess.run(
            [docker_bin, "compose", "version"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return r.returncode == 0
    except Exception:
        return False


def check_updates() -> dict[str, Any]:
    remote, error = _fetch_remote()
    remote_ver = (remote or {}).get("version") or APP_VERSION
    update_available = _parts(remote_ver) > _parts(APP_VERSION)
    has_channel = bool((settings.update_channel_url or "").strip())
    has_install = bool((settings.install_host_path or "").strip())
    docker_ok = _docker_cli_ok()
    can_apply = bool(
        settings.enable_self_update
        and has_install
        and (has_channel or (settings.update_git_url or "").strip())
        and docker_ok
    )
    raw_log = list((remote or {}).get("changelog") or [])
    delta = changelog_since(APP_VERSION, raw_log)
    if not delta and update_available and raw_log:
        # В канале часто одна строка про latest — покажем её.
        delta = raw_log[:1]
    apply_hint = None
    if settings.enable_self_update and has_install and not docker_ok:
        apply_hint = (
            "В backend-контейнере нет docker CLI — автоустановка недоступна. "
            "Нужен ручной деплой (deploy.sh) один раз."
        )
    return {
        "current_version": APP_VERSION,
        "latest_version": remote_ver,
        "update_available": update_available,
        "can_apply": can_apply and update_available,
        "apply_hint": apply_hint,
        "remote": {
            "version": remote_ver,
            "changelog": delta,
            "released_at": (remote or {}).get("released_at"),
            "images": (remote or {}).get("images") or {},
        },
        "error": error,
    }


def _android_from_remote(remote: dict | None) -> dict[str, Any]:
    local = local_android_manifest()
    raw = (remote or {}).get("android") if isinstance(remote, dict) else None
    if not isinstance(raw, dict) or not raw:
        return dict(local)
    out = dict(local)
    out.update({k: v for k, v in raw.items() if v is not None})
    return out


def android_info() -> dict[str, Any]:
    """Актуальный манифест Android-приложения (канал или локальный)."""
    remote, error = _fetch_remote()
    android = _android_from_remote(remote)
    return {
        "version": str(android.get("version") or local_android_manifest()["version"]),
        "versionCode": int(android.get("versionCode") or local_android_manifest()["versionCode"]),
        "changelog": list(android.get("changelog") or [])[:3],
        "download_path": "/api/android/apk",
        "error": error,
    }


def check_android_updates(current_version: str, current_code: int = 0) -> dict[str, Any]:
    remote, error = _fetch_remote()
    android = _android_from_remote(remote)
    latest = str(android.get("version") or current_version or "0")
    latest_code = int(android.get("versionCode") or 0)
    cur_code = int(current_code or 0)
    if latest_code and cur_code:
        update_available = latest_code > cur_code
    else:
        update_available = _parts(latest) > _parts(current_version or "0")
    raw_log = list(android.get("changelog") or [])
    delta = changelog_since(current_version or "0", raw_log)
    if not delta and update_available and raw_log:
        delta = raw_log[:1]
    return {
        "current_version": current_version,
        "current_version_code": cur_code,
        "latest_version": latest,
        "latest_version_code": latest_code,
        "update_available": update_available,
        "download_path": "/api/android/apk",
        "remote": {
            "version": latest,
            "versionCode": latest_code,
            "changelog": delta,
        },
        "error": error,
    }


def _android_cache_dir() -> Path:
    root = Path(settings.upload_dir) / "android"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _android_cache_apk() -> Path:
    return _android_cache_dir() / "Pro-Works.apk"


def _android_cache_meta() -> Path:
    return _android_cache_dir() / "meta.json"


def _repo_apk_candidates() -> list[Path]:
    """Локальные копии APK рядом с установкой / в репозитории."""
    names = ("Pro-Works.apk", "app-debug.apk", "pro-works.apk")
    bases = [
        Path(settings.install_root or "/install") / "releases" / "android",
        Path("/app/releases/android"),
        Path(__file__).resolve().parents[3] / "releases" / "android",
    ]
    out: list[Path] = []
    for base in bases:
        for name in names:
            p = base / name
            if p.is_file() and p.stat().st_size > 1000:
                out.append(p)
    return out


def _write_android_cache(src: Path, version: str, version_code: int) -> Path:
    dest = _android_cache_apk()
    shutil.copyfile(src, dest)
    _android_cache_meta().write_text(
        json.dumps(
            {"version": version, "versionCode": version_code, "updated_at": datetime.utcnow().isoformat()},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return dest


def _download_apk_to_cache(apk_url: str, version: str, version_code: int) -> Path:
    headers = {"User-Agent": "ProWorks-AndroidDownload/1.0"}
    token = (settings.update_registry_token or settings.update_git_token or "").strip()
    if token:
        headers["Authorization"] = f"token {token}"
    req = urllib.request.Request(apk_url, headers=headers)
    dest = _android_cache_apk()
    tmp = dest.with_suffix(".apk.part")
    with urllib.request.urlopen(req, timeout=180) as resp, tmp.open("wb") as out:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
    if tmp.stat().st_size < 1000:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Скачанный APK слишком маленький — проверьте apk_url в version.json")
    tmp.replace(dest)
    _android_cache_meta().write_text(
        json.dumps(
            {"version": version, "versionCode": version_code, "updated_at": datetime.utcnow().isoformat()},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return dest


def resolve_android_apk() -> Path:
    """
    Отдаёт файл APK: кэш uploads → локальный releases/android → скачивание по apk_url канала.
    """
    remote, error = _fetch_remote()
    android = _android_from_remote(remote)
    version = str(android.get("version") or "")
    version_code = int(android.get("versionCode") or 0)
    apk_url = str(android.get("apk_url") or "").strip()

    meta_path = _android_cache_meta()
    cache = _android_cache_apk()
    if cache.is_file() and cache.stat().st_size > 1000 and meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if int(meta.get("versionCode") or 0) == version_code and str(meta.get("version") or "") == version:
                return cache
        except Exception:
            pass

    for local in _repo_apk_candidates():
        try:
            return _write_android_cache(local, version, version_code)
        except Exception:
            continue

    if not apk_url:
        raise RuntimeError(error or "В канале нет android.apk_url и локального APK")

    try:
        return _download_apk_to_cache(apk_url, version, version_code)
    except Exception as exc:  # noqa: BLE001
        if cache.is_file() and cache.stat().st_size > 1000:
            return cache
        raise RuntimeError(f"Не удалось получить APK: {exc}") from exc


def _read_job_file(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _helper_running(docker_bin: str) -> bool:
    try:
        r = subprocess.run(
            [docker_bin, "inspect", "-f", "{{.State.Running}}", HELPER_NAME],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return r.returncode == 0 and r.stdout.strip().lower() == "true"
    except Exception:
        return False


def _docker_bin() -> str:
    return "/usr/local/bin/docker" if Path("/usr/local/bin/docker").is_file() else "docker"


def job_status() -> dict[str, Any]:
    """Читает статус с /install и /uploads; чистит зависший running."""
    docker_bin = _docker_bin()
    candidates: list[dict[str, Any]] = []
    for p in _job_paths():
        data = _read_job_file(p)
        if data:
            candidates.append(data)

    if not candidates:
        return {"status": "idle"}

    def _key(d: dict) -> str:
        return str(d.get("finished_at") or d.get("started_at") or "")

    job = sorted(candidates, key=_key)[-1]
    status = job.get("status")

    if status == "running":
        helper_alive = _helper_running(docker_bin)
        if helper_alive:
            return job
        age_sec = 99999
        started = job.get("started_at")
        if started:
            try:
                started_dt = datetime.fromisoformat(str(started).replace("Z", ""))
                age_sec = (datetime.utcnow() - started_dt).total_seconds()
            except ValueError:
                pass
        if age_sec < 90:
            return job
        job = {
            **job,
            "status": "failed",
            "finished_at": datetime.utcnow().isoformat(),
            "message": job.get("message")
            or "Обновление прервалось. Нажмите «Установить» ещё раз.",
        }
        _write_job(job)

    return job


def _write_job(data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    for path in _job_paths():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload, encoding="utf-8")
        except Exception:
            continue


def start_apply() -> dict[str, Any]:
    if not settings.enable_self_update:
        raise RuntimeError("Автообновление отключено на этом сервере")
    install = settings.install_root or "/install"
    host_path = (settings.install_host_path or "").strip()
    if not host_path:
        raise RuntimeError("INSTALL_HOST_PATH не задан (каталог с docker-compose.yml и .env на хосте)")
    if not Path(install).is_dir():
        raise RuntimeError(f"Каталог установки не смонтирован: {install}")

    legacy_git = bool((settings.update_git_url or "").strip()) and Path(
        install, "deploy", "self-update.sh"
    ).is_file()
    if not legacy_git and not (settings.update_channel_url or "").strip():
        raise RuntimeError("UPDATE_CHANNEL_URL не задан")

    docker_bin = _docker_bin()
    try:
        sock = subprocess.run(
            [docker_bin, "info"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if sock.returncode != 0:
            raise RuntimeError(
                "Нет доступа к Docker socket. Нужны volume: docker.sock и ENABLE_SELF_UPDATE."
            )
        compose = subprocess.run(
            [docker_bin, "compose", "version"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if compose.returncode != 0:
            raise RuntimeError(
                "В образе нет docker compose plugin. Обновите backend-образ вручную один раз."
            )
    except FileNotFoundError as e:
        raise RuntimeError("В контейнере нет docker CLI") from e

    with _job_lock:
        cur = job_status()
        if cur.get("status") == "running" and _helper_running(docker_bin):
            return cur

        subprocess.run(
            [docker_bin, "rm", "-f", HELPER_NAME],
            capture_output=True,
            text=True,
            timeout=30,
        )

        started_at = datetime.utcnow().isoformat()
        job = {
            "status": "running",
            "started_at": started_at,
            "finished_at": None,
            "message": "Обновление запущено… Обычно несколько минут.",
            "log": "",
            "elapsed_hint_min": "2–8" if not legacy_git else "5–15",
        }
        _write_job(job)

        image_name = "prorabot-backend:latest"
        # Имя compose-стека берём у своего контейнера (alexandria у издателя, prorabot у старых клиентов)
        project = os.environ.get("COMPOSE_PROJECT_NAME") or "prorabot"
        try:
            cid = Path("/etc/hostname").read_text(encoding="utf-8").strip()
            img = subprocess.run(
                [
                    docker_bin,
                    "inspect",
                    "-f",
                    '{{.Config.Image}}|{{index .Config.Labels "com.docker.compose.project"}}',
                    cid,
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if img.returncode == 0 and img.stdout.strip():
                image, _, label = img.stdout.strip().partition("|")
                image_name = image or image_name
                project = label or project
        except Exception:
            pass

        if legacy_git:
            env_args = [
                "-e",
                "INSTALL_ROOT=/install",
                "-e",
                f"UPDATE_GIT_URL={settings.update_git_url}",
                "-e",
                f"UPDATE_GIT_TOKEN={settings.update_git_token or ''}",
                "-e",
                f"UPDATE_GIT_REF={settings.update_git_ref or 'main'}",
                "-e",
                f"UPDATE_JOB_STARTED_AT={started_at}",
                "-e",
                f"COMPOSE_PROJECT_NAME={project}",
            ]
            cmd = ["sh", "/install/deploy/self-update.sh"]
        else:
            env_args = [
                "-e",
                "INSTALL_ROOT=/install",
                "-e",
                f"UPDATE_CHANNEL_URL={settings.update_channel_url or ''}",
                "-e",
                f"UPDATE_REGISTRY_USER={settings.update_registry_user or ''}",
                "-e",
                f"UPDATE_REGISTRY_TOKEN={settings.update_registry_token or settings.update_git_token or ''}",
                "-e",
                f"UPDATE_JOB_STARTED_AT={started_at}",
                "-e",
                f"COMPOSE_PROJECT_NAME={project}",
            ]
            cmd = ["proworks-self-update"]

        run = subprocess.run(
            [
                docker_bin,
                "run",
                "-d",
                "--name",
                HELPER_NAME,
                "--rm",
                "-v",
                f"{host_path}:/install",
                "-v",
                "/var/run/docker.sock:/var/run/docker.sock",
                *env_args,
                "-w",
                "/install",
                image_name,
                *cmd,
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if run.returncode != 0:
            err = (run.stderr or run.stdout or "docker run failed").strip()
            failed = {
                "status": "failed",
                "started_at": started_at,
                "finished_at": datetime.utcnow().isoformat(),
                "message": f"Не удалось запустить helper: {err[:500]}",
                "log": err[-4000:],
            }
            _write_job(failed)
            return failed

        def watcher():
            for _ in range(60 * 45 // 5):
                time.sleep(5)
                if _helper_running(docker_bin):
                    try:
                        cur_job = (
                            _read_job_file(_install_job_path())
                            or _read_job_file(_uploads_job_path())
                            or {}
                        )
                        if cur_job.get("status") == "running":
                            started = cur_job.get("started_at") or started_at
                            try:
                                dt = datetime.fromisoformat(str(started).replace("Z", ""))
                                if not (cur_job.get("message") or "").strip():
                                    cur_job["message"] = "Идёт обновление…"
                                cur_job["elapsed_sec"] = max(
                                    0, int((datetime.utcnow() - dt).total_seconds())
                                )
                                _write_job(cur_job)
                            except ValueError:
                                pass
                    except Exception:
                        pass
                    continue
                final = _read_job_file(_install_job_path()) or _read_job_file(_uploads_job_path())
                if final and final.get("status") in ("success", "failed"):
                    return
                _write_job(
                    {
                        "status": "failed",
                        "started_at": started_at,
                        "finished_at": datetime.utcnow().isoformat(),
                        "message": "Обновление завершилось без статуса. Нажмите «Установить» ещё раз.",
                        "log": "",
                    }
                )
                return

        threading.Thread(target=watcher, name="update-watcher", daemon=True).start()
        return job
