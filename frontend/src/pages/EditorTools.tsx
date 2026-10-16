import { useState } from 'react'
import { PageHeader, Tabs } from '../components/ui'
import { useT } from '../state/app'
import { FspTab } from './AdminFsp'
import { ReportsTab } from './AdminReports'

/** The page of the physician editors (role "editor", or an administrator): they write, correct and review the doctor-language conversations and work through the reports on questions. */
export default function EditorTools() {
  const t = useT()
  const [tab, setTab] = useState<'fsp' | 'reports'>('reports')
  return (
    <>
      <PageHeader title={t('editor.title')} sub={t('editor.sub')} />
      <Tabs tabs={[{ id: 'reports', label: t('editor.reports') }, { id: 'fsp', label: t('nav.fsp') }]} value={tab} onChange={setTab} />
      {tab === 'fsp' ? <FspTab /> : <ReportsTab />}
    </>
  )
}
