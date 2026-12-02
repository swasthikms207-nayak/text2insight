import React, { useState, useEffect, useMemo } from 'react';
import {
  BarChart, Bar,
  LineChart, Line,
  AreaChart, Area,
  PieChart, Pie, Cell,
  ScatterChart, Scatter,
  XAxis, YAxis, CartesianGrid,
  Tooltip, Legend, ResponsiveContainer
} from 'recharts';
import { BarChart3, LineChart as LineIcon, PieChart as PieIcon, Activity, Maximize2 } from 'lucide-react';

// Monochromatic Blue Color Spectrum (Google Blue #1A73E8 primary)
const MONO_BLUE_PALETTE = [
  '#1A73E8', // Primary Google Blue
  '#4285F4', // Medium Blue
  '#1557B0', // Deep Indigo Blue
  '#8AB4F8', // Soft Sky Blue
  '#0D47A1', // Navy Midnight Blue
  '#1A73E8', // Vibrant Cornflower Blue
  '#AECBFA', // Pale Ice Blue
  '#174EA6'  // Slate Royal Blue
];

const CustomTooltip = ({ active, payload, label }) => {
  if (active && payload && payload.length) {
    return (
      <div className="bg-white/95 backdrop-blur-md p-3 rounded-xl border border-[#D2E3FC] shadow-lg text-xs space-y-1">
        <p className="font-bold text-[#1E293B] border-b border-[#E2E8F0] pb-1">{label}</p>
        {payload.map((entry, index) => (
          <div key={`item-${index}`} className="flex items-center justify-between gap-4">
            <span className="flex items-center gap-1.5 text-[#5F6368]">
              <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: entry.color }} />
              {entry.name}:
            </span>
            <span className="font-semibold text-[#1A73E8] font-mono">
              {typeof entry.value === 'number' ? entry.value.toLocaleString() : entry.value}
            </span>
          </div>
        ))}
      </div>
    );
  }
  return null;
};

export default function ChartView({ chartSpec }) {
  if (!chartSpec || chartSpec.chart_type === 'none' || !chartSpec.data || chartSpec.data.length === 0) {
    return null;
  }

  const { x_key, y_keys = [], labels = {}, data = [] } = chartSpec;

  const allKeys = useMemo(() => (data.length > 0 ? Object.keys(data[0]) : []), [data]);
  const numericKeys = useMemo(
    () =>
      allKeys.filter((k) =>
        data.some((row) => typeof row[k] === 'number' && Number.isFinite(row[k]))
      ),
    [allKeys, data]
  );

  // Active chart type and axis overrides
  const [selectedType, setSelectedType] = useState(chartSpec.chart_type || 'bar');
  const [selectedX, setSelectedX] = useState(x_key || allKeys[0] || '');
  const [selectedY, setSelectedY] = useState(y_keys[0] || numericKeys[0] || allKeys[1] || '');

  useEffect(() => {
    setSelectedType(chartSpec.chart_type || 'bar');
    setSelectedX(x_key || allKeys[0] || '');
    setSelectedY(y_keys[0] || numericKeys[0] || allKeys[1] || '');
  }, [chartSpec, x_key, y_keys, allKeys, numericKeys]);

  const activeYKeys = selectedY ? [selectedY] : y_keys;

  return (
    <div className="bg-white rounded-2xl border border-[#D2E3FC] p-5 shadow-xs transition-all space-y-4">
      
      {/* Header & Type Selector */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-[#1E293B] flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-[#1A73E8]" />
            {chartSpec.title || 'Data Visualization'}
          </h3>
          {chartSpec.description && (
            <p className="text-xs text-[#5F6368] mt-0.5">{chartSpec.description}</p>
          )}
        </div>

        {/* Chart Type & Axis Override Dropdowns */}
        <div className="no-print flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 bg-[#F8FAFD] border border-[#E2E8F0] rounded-xl px-2.5 py-1">
            <span className="text-[11px] font-medium text-[#5F6368]">Type</span>
            <select
              value={selectedType}
              onChange={(e) => setSelectedType(e.target.value)}
              aria-label="Chart Type"
              className="text-xs font-semibold text-[#1E293B] bg-white focus:outline-hidden cursor-pointer"
            >
              <option value="bar">Bar</option>
              <option value="line">Line</option>
              <option value="area">Area</option>
              {data.length <= 10 && <option value="pie">Pie</option>}
              <option value="scatter">Scatter</option>
            </select>
          </div>

          {allKeys.length > 0 && (
            <div className="flex items-center gap-1.5 bg-[#F8FAFD] border border-[#E2E8F0] rounded-xl px-2.5 py-1">
              <span className="text-[11px] font-medium text-[#5F6368]">X</span>
              <select
                value={selectedX}
                onChange={(e) => setSelectedX(e.target.value)}
                aria-label="X-Axis Column"
                className="text-xs font-semibold text-[#1E293B] bg-white focus:outline-hidden cursor-pointer max-w-[130px]"
              >
                {allKeys.map((col) => (
                  <option key={col} value={col}>
                    {labels[col] || col}
                  </option>
                ))}
              </select>
            </div>
          )}

          {(numericKeys.length > 0 || allKeys.length > 0) && (
            <div className="flex items-center gap-1.5 bg-[#F8FAFD] border border-[#E2E8F0] rounded-xl px-2.5 py-1">
              <span className="text-[11px] font-medium text-[#5F6368]">Y</span>
              <select
                value={selectedY}
                onChange={(e) => setSelectedY(e.target.value)}
                aria-label="Y-Axis Column"
                className="text-xs font-semibold text-[#1E293B] bg-white focus:outline-hidden cursor-pointer max-w-[130px]"
              >
                {(numericKeys.length > 0 ? numericKeys : allKeys).map((col) => (
                  <option key={col} value={col}>
                    {labels[col] || col}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </div>

      {/* Chart Canvas Area */}
      <div className="w-full h-72 sm:h-80 pt-2">
        <ResponsiveContainer width="100%" height="100%">
          {selectedType === 'bar' && (
            <BarChart data={data} margin={{ top: 10, right: 20, left: 0, bottom: 25 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E2E8F0" />
              <XAxis
                dataKey={selectedX}
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={{ stroke: '#CBD5E1' }}
                tickLine={false}
                interval={0}
                angle={data.length > 6 ? -25 : 0}
                textAnchor={data.length > 6 ? 'end' : 'middle'}
              />
              <YAxis
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(val) => (val >= 1000 ? `${(val / 1000).toFixed(1)}k` : val)}
              />
              <Tooltip content={<CustomTooltip />} />
              {activeYKeys.length > 1 && <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />}
              {activeYKeys.map((yKey, index) => (
                <Bar
                  key={yKey}
                  dataKey={yKey}
                  name={labels[yKey] || yKey}
                  fill={MONO_BLUE_PALETTE[index % MONO_BLUE_PALETTE.length]}
                  radius={[6, 6, 0, 0]}
                  maxBarSize={48}
                />
              ))}
            </BarChart>
          )}

          {selectedType === 'line' && (
            <LineChart data={data} margin={{ top: 10, right: 20, left: 0, bottom: 25 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E2E8F0" />
              <XAxis
                dataKey={selectedX}
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={{ stroke: '#CBD5E1' }}
                tickLine={false}
                angle={data.length > 6 ? -25 : 0}
                textAnchor={data.length > 6 ? 'end' : 'middle'}
              />
              <YAxis
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(val) => (val >= 1000 ? `${(val / 1000).toFixed(1)}k` : val)}
              />
              <Tooltip content={<CustomTooltip />} />
              {activeYKeys.length > 1 && <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />}
              {activeYKeys.map((yKey, index) => (
                <Line
                  key={yKey}
                  type="monotone"
                  dataKey={yKey}
                  name={labels[yKey] || yKey}
                  stroke={MONO_BLUE_PALETTE[index % MONO_BLUE_PALETTE.length]}
                  strokeWidth={2.5}
                  dot={{ r: 4, fill: '#FFFFFF', stroke: MONO_BLUE_PALETTE[index % MONO_BLUE_PALETTE.length], strokeWidth: 2 }}
                  activeDot={{ r: 6 }}
                />
              ))}
            </LineChart>
          )}

          {selectedType === 'area' && (
            <AreaChart data={data} margin={{ top: 10, right: 20, left: 0, bottom: 25 }}>
              <defs>
                <linearGradient id="blueGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#1A73E8" stopOpacity={0.4}/>
                  <stop offset="95%" stopColor="#1A73E8" stopOpacity={0.02}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E2E8F0" />
              <XAxis
                dataKey={selectedX}
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={{ stroke: '#CBD5E1' }}
                tickLine={false}
              />
              <YAxis
                tick={{ fontSize: 11, fill: '#64748B' }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip content={<CustomTooltip />} />
              {activeYKeys.map((yKey, index) => (
                <Area
                  key={yKey}
                  type="monotone"
                  dataKey={yKey}
                  name={labels[yKey] || yKey}
                  stroke="#1A73E8"
                  strokeWidth={2.5}
                  fillOpacity={1}
                  fill="url(#blueGradient)"
                />
              ))}
            </AreaChart>
          )}

          {selectedType === 'pie' && (
            <PieChart>
              <Tooltip content={<CustomTooltip />} />
              <Pie
                data={data}
                dataKey={selectedY}
                nameKey={selectedX}
                cx="50%"
                cy="50%"
                innerRadius={60}
                outerRadius={95}
                paddingAngle={3}
              >
                {data.map((entry, index) => (
                  <Cell
                    key={`cell-${index}`}
                    fill={MONO_BLUE_PALETTE[index % MONO_BLUE_PALETTE.length]}
                  />
                ))}
              </Pie>
              <Legend wrapperStyle={{ fontSize: '11px' }} />
            </PieChart>
          )}

          {selectedType === 'scatter' && (
            <ScatterChart margin={{ top: 10, right: 20, left: 0, bottom: 25 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
              <XAxis dataKey={selectedX} name={labels[selectedX] || selectedX} tick={{ fontSize: 11 }} />
              <YAxis dataKey={selectedY} name={labels[selectedY] || selectedY} tick={{ fontSize: 11 }} />
              <Tooltip cursor={{ strokeDasharray: '3 3' }} />
              <Scatter name="Points" data={data} fill="#1A73E8" />
            </ScatterChart>
          )}
        </ResponsiveContainer>
      </div>

    </div>
  );
}
