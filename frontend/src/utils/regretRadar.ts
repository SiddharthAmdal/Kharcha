export type RegretRecord = {
  transaction_id?: string
  merchant: string
  amount: number
  category?: string
  date?: string
  note?: string | null
}

export type RegretRadarMatch = {
  matches: RegretRecord[]
  matchCount: number
  totalAmount: number
  latestMatch: RegretRecord
}

const STOP_WORDS = new Set([
  'the', 'and', 'for', 'with', 'from', 'this', 'that', 'can', 'afford', 'buy',
  'spent', 'spend', 'paid', 'pay', 'via', 'upi', 'cash', 'rupees', 'inr',
  'want', 'need', 'should', 'have', 'what', 'how', 'much', 'about', 'today',
  'yesterday', 'just', 'some', 'more', 'was', 'were', 'are', 'not', 'but',
  'kal', 'aaj', 'mein', 'aur', 'hai', 'hain', 'gaya', 'kharch', 'hua', 'bache',
  'bacha', 'wallet', 'please', 'roast', 'regret', 'regretted',
])

const CATEGORY_KEYWORDS: Record<string, string[]> = {
  food_dining: [
    'swiggy', 'zomato', 'food', 'coffee', 'chai', 'cafe', 'dinner', 'lunch',
    'biryani', 'pizza', 'burger', 'snack', 'snacks', 'craving', 'midnight',
    'delivery', 'order', 'starbucks', 'third', 'wave', 'canteen', 'tapri',
  ],
  shopping: [
    'sneaker', 'sneakers', 'shoe', 'shoes', 'hoodie', 'clothes', 'shirt',
    'jacket', 'myntra', 'ajio', 'zudio', 'shopping', 'watch', 'bag', 'apparel',
  ],
  electronics: [
    'headphone', 'headphones', 'earphone', 'earphones', 'airpods', 'sony',
    'boat', 'jbl', 'gadget', 'keyboard', 'mouse', 'phone', 'laptop', 'tech',
  ],
  entertainment: [
    'movie', 'movies', 'cinema', 'concert', 'party', 'club', 'game', 'gaming', 'ott',
  ],
  transport: [
    'uber', 'ola', 'auto', 'cab', 'rapido', 'metro', 'ride',
  ],
  subscriptions: [
    'spotify', 'netflix', 'youtube', 'prime', 'hotstar', 'subscription', 'plan',
  ],
}

function tokenize(text: string): string[] {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter((tok) => tok.length >= 3 && !STOP_WORDS.has(tok))
}

export function matchRegretRadar(
  rawInput: string,
  regrets: RegretRecord[],
): RegretRadarMatch | null {
  const trimmed = (rawInput || '').trim()
  if (trimmed.length < 3 || !regrets.length) return null

  const lowerInput = trimmed.toLowerCase()
  const tokens = tokenize(trimmed)
  if (!tokens.length) return null

  const matched = regrets.filter((item) => {
    const merchant = (item.merchant || '').toLowerCase()
    const note = (item.note || '').toLowerCase()
    const category = (item.category || '').toLowerCase()
    const catWords = CATEGORY_KEYWORDS[category] || []
    const itemTokens = new Set([...tokenize(merchant), ...tokenize(note)])

    // Direct phrase match (e.g. "late night", "third wave")
    if (lowerInput.includes('late night') && (note.includes('late night') || category === 'food_dining')) {
      return true
    }

    for (const tok of tokens) {
      if (merchant.includes(tok) || note.includes(tok)) return true
      if (itemTokens.has(tok)) return true
      if (catWords.includes(tok)) return true
    }
    return false
  })

  if (!matched.length) return null

  const sorted = [...matched].sort((a, b) => (b.date || '').localeCompare(a.date || ''))
  const totalAmount = sorted.reduce((sum, item) => sum + (Number(item.amount) || 0), 0)

  return {
    matches: sorted,
    matchCount: sorted.length,
    totalAmount,
    latestMatch: sorted[0],
  }
}
