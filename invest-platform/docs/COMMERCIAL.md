# Commercial viability

Short version: **use it personally first, track its calls against SPY for 6–12 months, and only then
decide.** The software is the cheap part; data licensing and regulation are the expensive parts.

## Deployment paths
| Path | What changes | Effort |
|---|---|---|
| Personal (now) | Runs on your computer or a small VM; Cloudflare Tunnel + Access for phone access | Low |
| Friends/beta (BYOK) | Each user brings their own AI key; you still need licensed data if they are not just you | Medium |
| Multi-tenant SaaS | Postgres with `tenant_id` on every row + row-level security, real auth (Cloudflare Access/Clerk/Auth0), job queue for AI runs, per-tenant spend ledger (already modelled in the `spend` table), Stripe metering | High |

## Tiers (hypotheses, not validated prices)
| Tier | Price | Gate | Our cost driver |
|---|---|---|---|
| Free | $0 | Evidence briefs, 1 watchlist | Data only |
| Investor | $19 | Watchlists, reports, journal | Data |
| Pro | $49 | AI committee, N runs/month | ~$0.8 per AI run (planning estimate) |
| Advanced | $99 | Backtests, scheduled reports | Data + compute |
| BYOK | lower fee | User pays AI directly | Removes AI cost risk |

Unit economics at Pro: if a user runs 20 AI reports a month at ~$0.83 = ~$17 AI cost + data
licence share + Stripe ~3% ⇒ gross margin roughly 50–60% before support. BYOK or run caps protect
margin. **Data licensing can dominate:** redistribution licences for real-time or even delayed
exchange data often cost thousands per month plus per-user exchange fees. Yahoo's endpoints cannot
be used for a paid product.

## Regulation (US; get a securities lawyer before charging)
- Personalised buy/sell recommendations for a fee can make you an **investment adviser** (Advisers
  Act / state registration). The "publisher's exclusion" (Lowe v. SEC) generally covers impersonal,
  general, regularly published content, not advice tailored to a user's portfolio. Portfolio-specific
  AI ratings sit close to that line.
- Clear disclaimers, no performance claims without audited evidence, and no automated order routing
  (paper trading only) reduce but do not remove risk.
- As a federal employee: check your agency's outside-employment and financial-disclosure rules before
  operating a paid investment-research business.
- Privacy: portfolio data is sensitive personal financial data; a SaaS needs a privacy policy,
  encryption at rest, and deletion on request.
