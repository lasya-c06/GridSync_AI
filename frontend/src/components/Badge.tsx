export default function Badge({ value, tone }: { value: string; tone?: string }) { return <span className={`badge ${tone || value.toLowerCase()}`}>{value.replace('_', ' ')}</span> }
