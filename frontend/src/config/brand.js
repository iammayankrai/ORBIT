// Single source of truth for brand identity. Change BRAND_NAME here (or set
// VITE_BRAND_NAME at build time) to re-skin the entire site with no other
// code changes.
export const BRAND_NAME = import.meta.env.VITE_BRAND_NAME || 'Orbit'
export const BRAND_TAGLINE = 'AI, automation & software studio'
export const BRAND_DESCRIPTION =
  'AI agents, chatbots, voice and WhatsApp automation, websites, SaaS platforms, CRM tools and Power BI analytics — designed, built and supported end to end.'

// The person behind Orbit — shown in the About section and the footer.
export const FOUNDER = {
  name: 'Mayank Rai',
  role: 'Founder',
  tagline: 'Senior Data Engineer building AI, automation and analytics products',
  stack: ['Data Engineering', 'AI', 'Python', 'SQL', 'FastAPI', 'React'],
  portfolio: 'https://mayank-rai.pages.dev',
  linkedin: 'https://www.linkedin.com/in/mayank-rai-08a363137/',
  // Where project briefs go (the address published on the portfolio).
  email: 'Mayank.shift@gmail.com',
}

export const COMPANY = {
  legalName: `${BRAND_NAME} Technologies`,
  foundedYear: 2026,
  linkedin: FOUNDER.linkedin,
  email: FOUNDER.email,
}
