import { PageHeader } from '../components/ui'
import { useT } from '../state/app'
import { FspTab } from './AdminFsp'

/** The page of the physician editors (role "editor", or an administrator): they write, correct and review the doctor-language conversations. */
export default function EditorTools() {
  const t = useT()
  return (
    <>
      <PageHeader title={t('editor.title')} sub={t('editor.sub')} />
      <FspTab />
    </>
  )
}
