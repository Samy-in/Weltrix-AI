import React from 'react';

function RiskGauge({ score, level }) {
  // Map score 0-100 to angle 0-180 degrees
  const angle = (score / 100) * 180;
  const radian = (angle * Math.PI) / 180;

  // SVG arc calculation
  const cx = 100, cy = 90, r = 70;
  const startX = cx - r;
  const startY = cy;
  const endX = cx + r * Math.cos(Math.PI - radian);
  const endY = cy - r * Math.sin(radian);
  const largeArc = angle > 90 ? 1 : 0;

  // Color based on level
  const getColor = () => {
    if (score >= 80) return '#ff4757';
    if (score >= 60) return '#ff6b35';
    if (score >= 30) return '#ffa502';
    return '#2ed573';
  };

  const color = getColor();

  return (
    <div className="risk-gauge">
      <svg viewBox="0 0 200 110" className="gauge-svg">
        {/* Background arc */}
        <path
          d={`M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`}
          fill="none"
          stroke="rgba(255,255,255,0.1)"
          strokeWidth="12"
          strokeLinecap="round"
        />
        {/* Active arc */}
        {score > 0 && (
          <path
            d={`M ${startX} ${startY} A ${r} ${r} 0 ${largeArc} 1 ${endX} ${endY}`}
            fill="none"
            stroke={color}
            strokeWidth="12"
            strokeLinecap="round"
            style={{ filter: `drop-shadow(0 0 6px ${color})` }}
          />
        )}
        {/* Score text */}
        <text x={cx} y={cy - 10} textAnchor="middle" fill={color} fontSize="28" fontWeight="700">
          {Math.round(score)}
        </text>
        <text x={cx} y={cy + 12} textAnchor="middle" fill="#8b8b9c" fontSize="11">
          RISK SCORE
        </text>
      </svg>
      <div className="gauge-label" style={{ color }}>
        {level}
      </div>
    </div>
  );
}

export default RiskGauge;
