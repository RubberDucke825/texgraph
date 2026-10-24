// Mirrors schema/graph.schema.json. Do not add fields here without updating the schema and CONTRACT.md.

export type EdgeSource = 'statement' | 'proof'

export interface TypeInfo {
  display: string   // "Theorem"
  abbrev: string    // "Thm"
  counter: string
  numbered: boolean
}

export interface BookInfo {
  name: string
  path: string
  main_file: string
  title: string
  parsed_at: string
  source_files: { path: string; mtime: number }[]
  types: Record<string, TypeInfo>
  /** Present when math was NOT pre-rendered (--math client): macro name → [body, nargs]. */
  macros?: Record<string, [string, number]>
  /** 'chtml' | 'svg' | 'client' | 'none' */
  math_output?: string
  /** 'client': node name/statement/proof HTML carries TeX in span.math (typeset on demand) even if the book is prerendered. */
  fragments_math?: string
}

export interface NodeLocation {
  file: string
  line: number
  chapter: string
  section: string
  section_title: string
  anchor: string
}

export interface GraphNode {
  id: string
  type: string
  number: string
  name_tex: string
  name_html: string
  name_text: string
  statement_tex: string
  statement_html: string
  proof_tex: string | null
  proof_html: string | null
  labels: string[]
  unlabeled: boolean
  location: NodeLocation
}

export interface GraphEdge {
  from: string   // dependency
  to: string     // result that uses it
  source: EdgeSource
  count: number
}

export interface GraphJson {
  schema_version: 1
  book: BookInfo
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export interface ParseReport {
  counts: { nodes: number; edges: number; refs_total: number; refs_to_nodes: number; refs_resolved_pct: number }
  unresolved_refs: { label: string; file: string; line: number; context: string; in_node: string | null }[]
  unlabeled_results: { id: string; type: string; file: string; line: number }[]
  non_result_refs: { label: string; kind: string; file: string; line: number; in_node: string | null }[]
  self_refs_dropped: unknown[]
  cycles: string[][]
  warnings: { file: string; line: number; message: string }[]
}
