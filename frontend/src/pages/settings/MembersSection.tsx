import { organizationApi } from '../../api/endpoints'
import { Badge } from '../../components/ui/Badge'
import { Card } from '../../components/ui/Card'
import { EmptyState, ErrorState, LoadingState } from '../../components/ui/States'
import { useApiResource } from '../../hooks/useApiResource'

const load = () => organizationApi.members()

/** Read-only list. Only administrators may see it (the server enforces this too). */
export function MembersSection() {
  const { state, reload } = useApiResource(load)

  return (
    <Card title="Team members">
      {state.status === 'loading' && <LoadingState />}
      {state.status === 'error' && <ErrorState error={state.error} onRetry={reload} />}
      {state.status === 'ready' &&
        (state.data.length === 0 ? (
          <EmptyState title="No members">Members you add will appear here.</EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Members of your organization</caption>
              <thead className="text-slate-500">
                <tr>
                  <th scope="col" className="py-2 pr-4 font-medium">
                    Email
                  </th>
                  <th scope="col" className="py-2 font-medium">
                    Role
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {state.data.map((member) => (
                  <tr key={member.user_id}>
                    <td className="py-2 pr-4">{member.email}</td>
                    <td className="py-2">
                      <Badge tone={member.role === 'admin' ? 'brand' : 'neutral'}>
                        {member.role}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
    </Card>
  )
}
