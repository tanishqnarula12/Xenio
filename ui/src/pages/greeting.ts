export function greeting(now = new Date()): string {
  const h = now.getHours();
  return h < 5 ? "Working late?" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}
