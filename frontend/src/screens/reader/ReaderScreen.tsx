import { useParams, useSearchParams } from 'react-router'
import { Reader } from './Reader.tsx'

/** Lecteur as a page, in free reading (R37), from a subject or a chapter: at ?page=,
 *  or at the last page read, within ?from= and ?to= when a chapter opens it. */
export function ReaderScreen() {
  const { resourceId } = useParams()
  const [search] = useSearchParams()
  const number = (name: string) => Number(search.get(name)) || undefined
  const [page, from, to] = [number('page'), number('from'), number('to')]
  return (
    <Reader
      key={resourceId}
      resourceId={Number(resourceId)}
      opening={{ page, within: from && to ? [from, to] : undefined }}
      free
    />
  )
}
