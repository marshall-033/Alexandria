import type { JSX } from 'react';

export type PlanPointType =
  | 'outlet'
  | 'outlet_double'
  | 'switch'
  | 'light'
  | 'appliance'
  | 'lan'
  | 'camera'
  | 'wifi'
  | 'access'
  | 'panel'
  | 'panel_weak';

export const CEILING_TYPES: ReadonlySet<PlanPointType> = new Set(['light', 'wifi']);

type StrokeProps = {
  stroke: string;
  fill: string;
  strokeWidth: number;
  vectorEffect: 'non-scaling-stroke';
  strokeLinecap: 'round';
  strokeLinejoin: 'round';
};

const common: StrokeProps = {
  stroke: 'currentColor',
  fill: 'none',
  strokeWidth: 1.6,
  vectorEffect: 'non-scaling-stroke',
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
};

function symbolShape(type: PlanPointType, s: number): JSX.Element {
  switch (type) {
    case 'outlet':
      return (
        <g>
          <path d={`M ${-0.45 * s} 0 A ${0.45 * s} ${0.45 * s} 0 0 0 ${0.45 * s} 0`} {...common} />
          <line x1={0} y1={0.45 * s} x2={0} y2={0.7 * s} {...common} />
          <line x1={-0.2 * s} y1={0.7 * s} x2={0.2 * s} y2={0.7 * s} {...common} />
        </g>
      );
    case 'outlet_double':
      return (
        <g>
          <path d={`M ${-0.45 * s} 0 A ${0.45 * s} ${0.45 * s} 0 0 0 ${0.45 * s} 0`} {...common} />
          <path d={`M ${-0.3 * s} 0 A ${0.3 * s} ${0.3 * s} 0 0 0 ${0.3 * s} 0`} {...common} />
          <line x1={0} y1={0.45 * s} x2={0} y2={0.7 * s} {...common} />
          <line x1={-0.2 * s} y1={0.7 * s} x2={0.2 * s} y2={0.7 * s} {...common} />
        </g>
      );
    case 'switch':
      return (
        <g>
          <circle cx={0} cy={0.55 * s} r={0.18 * s} {...common} />
          <line x1={0} y1={0.55 * s} x2={0.35 * s} y2={0.15 * s} {...common} />
          <line x1={0.4064 * s} y1={0.1994 * s} x2={0.2936 * s} y2={0.1006 * s} {...common} />
        </g>
      );
    case 'light':
      return (
        <g>
          <circle cx={0} cy={0} r={0.45 * s} {...common} />
          <line x1={-0.318 * s} y1={-0.318 * s} x2={0.318 * s} y2={0.318 * s} {...common} />
          <line x1={-0.318 * s} y1={0.318 * s} x2={0.318 * s} y2={-0.318 * s} {...common} />
        </g>
      );
    case 'appliance':
      return (
        <g>
          <rect x={-0.35 * s} y={0} width={0.7 * s} height={0.5 * s} {...common} />
          <circle cx={0} cy={0.25 * s} r={0.07 * s} fill="currentColor" stroke="none" />
        </g>
      );
    case 'lan':
      return (
        <polygon
          points={`${-0.35 * s},0 ${0.35 * s},0 0,${0.55 * s}`}
          {...common}
        />
      );
    case 'camera':
      return (
        <g>
          <rect x={-0.2 * s} y={0.05 * s} width={0.4 * s} height={0.4 * s} {...common} />
          <polygon
            points={`${-0.12 * s},${0.45 * s} ${0.12 * s},${0.45 * s} ${0.22 * s},${0.7 * s} ${-0.22 * s},${0.7 * s}`}
            {...common}
          />
        </g>
      );
    case 'wifi':
      return (
        <g>
          <circle cx={0} cy={0.25 * s} r={0.06 * s} fill="currentColor" stroke="none" />
          {[0.15, 0.3, 0.45].map((k) => {
            const r = k * s;
            const o = 0.70710678 * r;
            return (
              <path
                key={k}
                d={`M ${-o} ${0.25 * s - o} A ${r} ${r} 0 0 1 ${o} ${0.25 * s - o}`}
                {...common}
              />
            );
          })}
        </g>
      );
    case 'access':
      return (
        <g>
          <rect x={-0.15 * s} y={0} width={0.3 * s} height={0.35 * s} {...common} />
          <circle cx={0} cy={0.18 * s} r={0.08 * s} {...common} />
        </g>
      );
    case 'panel':
      return (
        <g>
          <rect x={-0.5 * s} y={0} width={s} height={0.35 * s} {...common} />
          <polygon
            points={`${-0.5 * s},0 ${-0.5 * s},${0.35 * s} ${0.5 * s},0`}
            {...common}
            fill="currentColor"
            fillOpacity={1}
          />
          <line x1={-0.5 * s} y1={0.35 * s} x2={0.5 * s} y2={0} {...common} />
        </g>
      );
    case 'panel_weak':
      return (
        <g>
          <rect x={-0.5 * s} y={0} width={s} height={0.35 * s} {...common} />
          <line x1={-0.5 * s} y1={0.12 * s} x2={0.5 * s} y2={0.12 * s} {...common} />
          <line x1={-0.5 * s} y1={0.23 * s} x2={0.5 * s} y2={0.23 * s} {...common} />
        </g>
      );
    default:
      return <g />;
  }
}

export function PlanSymbol({
  type,
  x,
  y,
  angle = 0,
  size = 0.28,
  selected = false,
  label,
}: {
  type: PlanPointType;
  x: number;
  y: number;
  angle?: number;
  size?: number;
  selected?: boolean;
  label?: string;
}): JSX.Element {
  const s = size;
  const rad = (angle * Math.PI) / 180;
  const ld = s * 1.35;
  const lx = -ld * Math.sin(rad);
  const ly = ld * Math.cos(rad);

  return (
    <g>
      <g transform={`translate(${x} ${y}) rotate(${angle})`}>
        {selected && (
          <circle
            cx={0}
            cy={s * 0.45}
            r={s * 0.85}
            fill="var(--plan-accent, #4f7cff)"
            fillOpacity={0.18}
            stroke="none"
          />
        )}
        {symbolShape(type, s)}
      </g>
      {label != null && (
        <g transform={`translate(${x} ${y})`}>
          <text x={lx} y={ly} fontSize={s * 0.45} textAnchor="middle" fill="currentColor">
            {label}
          </text>
        </g>
      )}
    </g>
  );
}
