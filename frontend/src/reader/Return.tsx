import type { GraphIndex } from '../data/loadGraph'
import { useSession, type Place } from '../state/session'

function describe(graph: GraphIndex, { id, map, session }: Place): string {
  if (map) return map.learn ? `learning ${graph.longLabel(map.learn)}` : 'the study map'
  if (session.graphOpen) return 'the graph'
  return id && graph.byId.has(id) ? graph.longLabel(id) : 'where you were'
}

export function Return() {
  const graph = useSession((s) => s.graph)
  const place = useSession((s) => s.places[s.places.length - 1])
  if (!graph || !place) return null
  const { returnTo, forgetPlaces } = useSession.getState()
  return (
    <div className="return">
      <div>
        <button type="button" data-testid="return" onClick={() => returnTo()}>← Back to {describe(graph, place)}</button>
        <button type="button" data-testid="return-dismiss" aria-label="Stay here" title="Stay here" onClick={() => forgetPlaces()}>×</button>
      </div>
    </div>
  )
}
