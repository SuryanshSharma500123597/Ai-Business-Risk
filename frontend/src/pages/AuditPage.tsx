import { useState } from "react";
import { useAudit } from "../api/queries";
import { EmptyState, ErrorState, Loading, PageHead } from "../components/ui";
import { EM_DASH, fmtDateTime, titleCase } from "../lib/format";

const PAGE_SIZE = 25;
const OBJECT_TYPES = ["", "company", "analysis", "scenario", "stress_test", "breach_policy", "weights", "user"];

export function AuditPage() {
  const [objectType, setObjectType] = useState("");
  const [page, setPage] = useState(0);
  const audit = useAudit({ object_type: objectType, limit: PAGE_SIZE, offset: page * PAGE_SIZE });

  return (
    <>
      <PageHead
        title="Audit log"
        subtitle="Append-only record of actions. Analysts see their own entries; admins see all."
      />
      <div className="card">
        <div className="field" style={{ maxWidth: 260 }}>
          <label htmlFor="au-type">Object type</label>
          <select
            id="au-type"
            value={objectType}
            onChange={(e) => {
              setObjectType(e.target.value);
              setPage(0);
            }}
          >
            {OBJECT_TYPES.map((t) => (
              <option key={t} value={t}>
                {t ? titleCase(t) : "All"}
              </option>
            ))}
          </select>
        </div>
        {audit.isPending ? (
          <Loading label="Loading audit log" />
        ) : audit.isError ? (
          <ErrorState error={audit.error} onRetry={() => void audit.refetch()} />
        ) : audit.data.items.length === 0 ? (
          <EmptyState title="No audit entries" />
        ) : (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Action</th>
                    <th>Object</th>
                    <th>Payload</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.data.items.map((e) => (
                    <tr key={e.id}>
                      <td className="small">{fmtDateTime(e.ts)}</td>
                      <td>
                        <code>{e.action}</code>
                      </td>
                      <td className="small">
                        {e.object_type ? titleCase(e.object_type) : EM_DASH}
                        {e.object_id && <div className="muted">{e.object_id.slice(0, 8)}…</div>}
                      </td>
                      <td className="small">{e.payload ? JSON.stringify(e.payload) : EM_DASH}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="row between" style={{ marginTop: "0.75rem" }}>
              <span className="small muted">
                {page * PAGE_SIZE + 1} to {page * PAGE_SIZE + audit.data.items.length} of {audit.data.total}
              </span>
              <span className="row">
                <button type="button" className="btn small" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
                  Previous
                </button>
                <button
                  type="button"
                  className="btn small"
                  disabled={(page + 1) * PAGE_SIZE >= audit.data.total}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </button>
              </span>
            </div>
          </>
        )}
      </div>
    </>
  );
}
