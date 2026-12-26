/** Display priority only. Exports retain the server's original column contract. */
export function prioritizeReportColumns(
  columns: string[],
  kind: string,
): string[] {
  const priorities: Record<string, string[]> = {
    inventory: [
      'hostname',
      'connection_status',
      'last_seen_at',
      'agent_version',
    ],
    assignments: ['employee_id', 'device_id', 'assigned_at', 'unassigned_at'],
    alerts: ['rule_name', 'event_summary', 'severity', 'status', 'occurred_at'],
  };
  const preferred = priorities[kind] ?? [];
  const rank = (column: string) => {
    const index = preferred.indexOf(column);
    return index < 0 ? preferred.length : index;
  };
  return [...columns].sort((a, b) => rank(a) - rank(b));
}
