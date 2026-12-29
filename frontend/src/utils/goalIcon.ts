const GOAL_ICON_RULES: Array<[RegExp, string]> = [
  [/\b(laptop|macbook|pc|computer|desktop|ipad|tablet)\b/i, '💻'],
  [/\b(phone|iphone|mobile|pixel|samsung|oneplus|smartphone)\b/i, '📱'],
  [/\b(trip|travel|goa|flight|vacation|holiday|europe|ladakh|manali|trek)\b/i, '✈️'],
  [/\b(bike|car|scooter|helmet|activa|bullet|vehicle|vespa|cycle)\b/i, '🏍️'],
  [/\b(headphone|headphones|airpod|airpods|earphone|earphones|audio|speaker|sony|bose)\b/i, '🎧'],
  [/\b(camera|lens|dslr|gopro|mirrorless)\b/i, '📷'],
  [/\b(emergency|fund|savings|safety|buffer|rainy|reserve)\b/i, '🛡️'],
  [/\b(rent|home|house|flat|pg|apartment|deposit|room)\b/i, '🏠'],
  [/\b(education|course|book|books|degree|exam|college|tuition|gate|cat|gre)\b/i, '📚'],
  [/\b(sneaker|sneakers|shoe|shoes|watch|fashion|clothes|jacket|hoodie|wardrobe)\b/i, '👟'],
]

export function getGoalIcon(goalName: string): string {
  const cleaned = (goalName || '').trim()
  if (!cleaned) return '🎯'
  for (const [pattern, emoji] of GOAL_ICON_RULES) {
    if (pattern.test(cleaned)) return emoji
  }
  return '🎯'
}

export function getGoalSubtitle(goalName: string): string {
  const cleaned = (goalName || '').trim()
  if (!cleaned || cleaned.toLowerCase() === 'your savings goal') {
    return 'Chai vs. Future Goal'
  }
  const shortName = cleaned.length > 22 ? `${cleaned.slice(0, 21).trim()}…` : cleaned
  return `Chai vs. ${shortName}`
}
