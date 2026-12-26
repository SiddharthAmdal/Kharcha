export function KharchaMark({ small = false }: { small?: boolean }) {
  return <svg className={small ? 'kharcha-mark mark-small' : 'kharcha-mark'} viewBox="0 0 44 44" role="img" aria-label="Kharcha chai cup mark">
    <path d="M8 13h23l-2 22H10L8 13Z" fill="#FF6B35" stroke="#18181B" strokeWidth="2.4" strokeLinejoin="round" />
    <path d="M31 17h3.7a5.1 5.1 0 0 1 0 10.2h-4.5" fill="none" stroke="#18181B" strokeWidth="2.4" strokeLinecap="round" />
    <path d="M13 8c-2-2 2-2.5 0-5M22 8c-2-2 2-2.5 0-5" fill="none" stroke="#18181B" strokeWidth="2" strokeLinecap="round" />
    <path d="M11 19h17M12 25h16M12 31h14" stroke="#FFFDF7" strokeWidth="1.6" strokeLinecap="round" />
    <circle cx="18" cy="16" r="1.7" fill="#18181B" />
    <path d="M24 16c1.2-2.2 2.4-2.2 3.2 0" fill="none" stroke="#18181B" strokeWidth="1.6" strokeLinecap="round" />
  </svg>
}
