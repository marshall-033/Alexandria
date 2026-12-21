import { NavLink } from 'react-router-dom'
import { t } from '../i18n'

/** Вкладки раздела «Объекты»: список объектов Александрии и покрытие на карте. */
export default function ObjectsTabs() {
  return (
    <div className="tabs">
      <NavLink to="/projects" end className={({ isActive }) => `tab${isActive ? ' active' : ''}`}>
        {t('Список')}
      </NavLink>
      <NavLink to="/projects/coverage" className={({ isActive }) => `tab${isActive ? ' active' : ''}`}>
        {t('Покрытие')}
      </NavLink>
    </div>
  )
}
