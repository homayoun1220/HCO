// Admin: per-family human-vs-AI throughput gap (public self-test data vs the
// best AI result per family). Positive gap = humans ahead.
export default function AdminHumanAi({ data }) {
  if (!data) return <p className="text-gray-400">Loading…</p>
  const rows = data.families
  if (!rows.length) return <p className="text-gray-400">No self-test data yet.</p>

  return (
    <div>
      <p className="text-xs text-gray-500 mb-4">
        Source: {data.source}. Human τh = median over sessions of floor(mean deadline ÷ mean pass latency). Sorted by gap. Sessions excluded as implausibly fast (scripted): {data.excluded_sessions ?? 0}.
      </p>
      <div className="overflow-x-auto rounded-xl border border-[#2a2a38]">
        <table className="w-full text-sm" data-testid="human-ai-table">
          <thead className="bg-card text-gray-400 text-left">
            <tr>
              <th className="px-3 py-2">Family</th>
              <th className="px-3 py-2">Sessions</th>
              <th className="px-3 py-2">Trials</th>
              <th className="px-3 py-2">Human acc.</th>
              <th className="px-3 py-2">Human latency</th>
              <th className="px-3 py-2">Human τh (median / pooled)</th>
              <th className="px-3 py-2">Best AI</th>
              <th className="px-3 py-2">AI τh</th>
              <th className="px-3 py-2">Gap</th>
              <th className="px-3 py-2">Accuracy by level</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((f) => (
              <tr key={f.family} className="border-t border-[#2a2a38] align-top">
                <td className="px-3 py-2 font-medium">{f.family}</td>
                <td className="px-3 py-2">{f.sessions}</td>
                <td className="px-3 py-2">{f.trials}</td>
                <td className="px-3 py-2">{f.accuracy == null ? '–' : `${Math.round(f.accuracy * 100)}%`}</td>
                <td className="px-3 py-2">{f.mean_pass_latency == null ? '–' : `${f.mean_pass_latency.toFixed(2)} s`}</td>
                <td className="px-3 py-2">
                  {f.human_tau_h_median ?? '–'} / {f.human_tau_h_pooled ?? '–'}
                </td>
                <td className="px-3 py-2 text-gray-300">
                  {f.ai ? (
                    <>
                      {f.ai.model}
                      <div className="text-xs text-gray-500">
                        {Math.round(f.ai.accuracy * 100)}% · {f.ai.source}
                      </div>
                    </>
                  ) : (
                    <span className="text-gray-500">not measured</span>
                  )}
                </td>
                <td className="px-3 py-2">{f.ai?.tau_h ?? '–'}</td>
                <td
                  className={`px-3 py-2 font-semibold ${
                    f.gap == null ? 'text-gray-500' : f.gap > 0 ? 'text-accent' : f.gap < 0 ? 'text-danger' : ''
                  }`}
                >
                  {f.gap == null ? '–' : f.gap > 0 ? `+${f.gap}` : f.gap}
                </td>
                <td className="px-3 py-2 text-xs text-gray-400 whitespace-nowrap">
                  {Object.entries(f.by_difficulty)
                    .map(([lvl, v]) => `L${lvl}: ${Math.round(v.accuracy * 100)}% (${v.trials})`)
                    .join(' · ')}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
