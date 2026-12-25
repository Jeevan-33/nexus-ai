import { useAuth } from '../auth/useAuth'
import { PageHeader } from '../components/ui/PageHeader'
import { MembersSection } from './settings/MembersSection'
import { OrganizationSection } from './settings/OrganizationSection'
import { PasswordSection } from './settings/PasswordSection'
import { SessionsSection } from './settings/SessionsSection'

export function SettingsPage() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'

  return (
    <>
      <PageHeader title="Settings" description="Your organization, team and account security." />
      <div className="space-y-6">
        <OrganizationSection canEdit={isAdmin} />
        {isAdmin && <MembersSection />}
        <SessionsSection />
        <PasswordSection />
      </div>
    </>
  )
}
