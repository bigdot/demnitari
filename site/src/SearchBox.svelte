<script>
  let { localities, onselect } = $props()

  const COUNTIES = {
    AB: 'Alba', AR: 'Arad', AG: 'Argeș', BC: 'Bacău', BH: 'Bihor',
    BN: 'Bistrița-Năsăud', BT: 'Botoșani', BV: 'Brașov', BR: 'Brăila',
    BZ: 'Buzău', CS: 'Caraș-Severin', CL: 'Călărași', CJ: 'Cluj',
    CT: 'Constanța', CV: 'Covasna', DB: 'Dâmbovița', DJ: 'Dolj', GL: 'Galați',
    GR: 'Giurgiu', GJ: 'Gorj', HR: 'Harghita', HD: 'Hunedoara', IL: 'Ialomița',
    IS: 'Iași', IF: 'Ilfov', MM: 'Maramureș', MH: 'Mehedinți', MS: 'Mureș',
    NT: 'Neamț', OT: 'Olt', PH: 'Prahova', SM: 'Satu Mare', SJ: 'Sălaj',
    SB: 'Sibiu', SV: 'Suceava', TR: 'Teleorman', TM: 'Timiș', TL: 'Tulcea',
    VS: 'Vaslui', VL: 'Vâlcea', VN: 'Vrancea', B: 'București', DIA: 'Diaspora',
  }
  const countyName = (code) => COUNTIES[code] ?? code

  let query = $state('')
  let active = $state(-1)
  let open = $state(false)

  function normalize(s) {
    return s
      .normalize('NFKD')
      .replace(/[̀-ͯ]/g, '')
      .toLowerCase()
      .trim()
  }

  // every word of the query must be a prefix of a word in the locality:
  // "sector 5" -> "bucuresti sectorul 5", "cluj nap" -> "cluj-napoca".
  // Priority: the matches at the start of the name, then the rest.
  function matches(search, tokens) {
    const words = search.split(/[\s-]+/)
    return tokens.every((t) => words.some((c) => c.startsWith(t)))
  }

  // match tier: exact (0) > prefix (1) > substring/token (2)
  function tier(search, q) {
    if (search === q) return 0
    if (search.startsWith(q)) return 1
    return 2
  }

  let results = $derived.by(() => {
    const q = normalize(query)
    if (q.length < 2) return []
    const tokens = q.split(/[\s-]+/).filter(Boolean)
    const match = localities.filter((l) => matches(l.cauta, tokens))
    match.sort((a, b) => {
      const ta = tier(a.cauta, q)
      const tb = tier(b.cauta, q)
      if (ta !== tb) return ta - tb
      // in the same tier: more urban first (low rang = city), then alphabetical
      if ((a.rang ?? 99) !== (b.rang ?? 99)) return (a.rang ?? 99) - (b.rang ?? 99)
      return a.nume.localeCompare(b.nume)
    })
    return match.slice(0, 12)
  })

  function select(loc) {
    query = `${loc.nume} (${loc.judet})`
    open = false
    active = -1
    onselect(loc)
  }

  function onkeydown(e) {
    if (!open || results.length === 0) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      active = (active + 1) % results.length
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      active = (active - 1 + results.length) % results.length
    } else if (e.key === 'Enter' && active >= 0) {
      e.preventDefault()
      select(results[active])
    } else if (e.key === 'Escape') {
      open = false
    }
  }
</script>

<div class="search">
  <input
    type="text"
    placeholder="Scrie localitatea ta…"
    bind:value={query}
    oninput={() => { open = true; active = -1 }}
    onkeydown={onkeydown}
    onfocus={() => (open = true)}
    aria-label="Caută localitatea"
    autocomplete="off"
  />
  {#if open && results.length > 0}
    <ul class="suggestions">
      {#each results as loc, i}
        <li>
          <button
            class:active={i === active}
            onmousedown={(e) => { e.preventDefault(); select(loc) }}
          >
            <span class="loc-name">{loc.nume}</span>
            <span class="county">{countyName(loc.judet)} ({loc.judet})</span>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</div>

<style>
  .search {
    position: relative;
    width: 100%;
  }

  input {
    width: 100%;
    font-size: 1.15rem;
    padding: 0.9rem 1.1rem;
    border: 1px solid var(--border);
    border-radius: 12px;
    background: var(--card);
    color: var(--text);
    box-shadow: var(--shadow);
    outline: none;
  }

  input:focus {
    border-color: var(--accent);
  }

  .suggestions {
    position: absolute;
    z-index: 10;
    width: 100%;
    margin-top: 0.4rem;
    list-style: none;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: var(--shadow);
    overflow: hidden;
  }

  .suggestions button {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    width: 100%;
    padding: 0.6rem 1.1rem;
    border: none;
    background: none;
    color: var(--text);
    font-size: 1rem;
    text-align: left;
    cursor: pointer;
  }

  .loc-name {
    font-weight: 500;
  }

  .suggestions button:hover,
  .suggestions button.active {
    background: var(--accent);
    color: #fff;
  }

  /* the county: a clear badge, always visible */
  .county {
    flex-shrink: 0;
    padding: 0.15rem 0.55rem;
    border-radius: 999px;
    background: var(--border);
    color: var(--text-muted);
    font-size: 0.8rem;
    font-weight: 600;
  }

  .suggestions button:hover .county,
  .suggestions button.active .county {
    background: rgba(255, 255, 255, 0.25);
    color: #fff;
  }
</style>
