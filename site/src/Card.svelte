<script>
  let { p, logos = {} } = $props()

  const NETWORKS = { facebook: 'Facebook', instagram: 'Instagram', x: 'X', linkedin: 'LinkedIn', youtube: 'YouTube', tiktok: 'TikTok' }

  let c = $derived(p.contacts ?? {})
  // socials is a list of {network: url}; extract the [network, url] pairs
  let socials = $derived(
    (c.socials ?? []).flatMap((s) => Object.entries(s)).filter(([k]) => k in NETWORKS)
  )

  // no party and no minority organization = de facto independent
  let independent = $derived(!p.partid && !p.organizatie)

  // the logos: the current one (party / organization / independent) in color,
  // the former parties in black and white, chronologically. Only the ones with
  // a real logo; no logo -> nothing.
  let logoList = $derived.by(() => {
    const out = []
    const seen = new Set()
    const current = p.partid_long ?? p.organizatie ?? (independent ? 'Indep.' : null)
    if (current && logos[current]) {
      out.push({
        src: `data/${logos[current]}`, current: true,
        name: p.partid ?? p.organizatie ?? 'Independent',
      })
      seen.add(current)
    }
    // most recent first (after the current one): descending by period
    const former = Object.entries(p.partide_precedente ?? {})
      .sort((a, b) => b[0].localeCompare(a[0]))
      .map(([, name]) => name)
    for (const name of former) {
      if (seen.has(name) || !logos[name]) continue
      out.push({ src: `data/${logos[name]}`, current: false, name })
      seen.add(name)
    }
    return out
  })
</script>

<article class="card">
  {#if p.foto}
    <img src={p.foto} alt="" loading="lazy" />
  {:else}
    <div class="no-photo">{p.prenume?.[0] ?? ''}{p.nume?.[0] ?? ''}</div>
  {/if}
  <div class="content">
    <div class="header">
      <h3>{p.prenume} {p.nume}</h3>
      {#if logoList.length}
        <div class="logos">
          {#each logoList as s}
            <img class="logo" class:former={!s.current} src={s.src} alt={s.name}
                 title={s.current ? s.name : `${s.name} (fost)`} loading="lazy" />
          {/each}
        </div>
      {/if}
    </div>

    <dl class="fields">
      <dt>Grup</dt>
      <dd>
        <span class="short">{p.grup}</span>
        {#if p.grup_long && p.grup_long !== p.grup}<span class="long">{p.grup_long}</span>{/if}
        {#if p.afiliere === 'afiliat'}<span class="long">(afiliat)</span>{/if}
      </dd>

      {#if p.organizatie}
        <dt>Organizație</dt>
        <dd>{p.organizatie}</dd>
      {:else}
        <dt>Partid</dt>
        <dd>
          {#if p.partid && p.partid !== 'Indep.'}
            <span class="short">{p.partid}</span>
            {#if p.partid_long && p.partid_long !== p.partid}<span class="long">{p.partid_long}</span>{/if}
          {:else}
            <span class="short">independent</span>
          {/if}
          {#if p.partid_mandat && p.partid_mandat !== p.partid}
            <span class="mandate">mandat: {p.partid_mandat}</span>
          {/if}
        </dd>
      {/if}

      {#if c.official_email}
        <dt>Email oficial</dt>
        <dd><a href="mailto:{c.official_email}">{c.official_email}</a></dd>
      {/if}

      {#if c.other_emails?.length}
        <dt>Email</dt>
        <dd>
          {#each c.other_emails as email}
            <div><a href="mailto:{email}">{email}</a></div>
          {/each}
        </dd>
      {/if}

      {#if c.numbers?.length}
        <dt>Telefon</dt>
        <dd>
          {#each c.numbers as nr}
            <div><a href="tel:{nr.replace(/\s/g, '')}">{nr}</a></div>
          {/each}
        </dd>
      {/if}

      {#if c.offices?.length}
        <dt>Birou</dt>
        <dd>
          {#each c.offices as address}
            <div>{address}</div>
          {/each}
        </dd>
      {/if}

      <dt>Linkuri</dt>
      <dd class="links">
        <a href={p.profil_url} target="_blank" rel="noopener">Profil oficial</a>
        {#if p.cv_url}
          · <a href={p.cv_url} target="_blank" rel="noopener">CV</a>
        {/if}
        {#if c.website}
          · <a href={c.website} target="_blank" rel="noopener">Site</a>
        {/if}
        {#each socials as [network, url]}
          · <a href={url} target="_blank" rel="noopener">{NETWORKS[network]}</a>
        {/each}
      </dd>
    </dl>
  </div>
</article>

<style>
  .card {
    display: flex;
    gap: 1rem;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: var(--shadow);
    padding: 1rem;
  }

  img,
  .no-photo {
    width: 150px;
    height: 200px; /* 3:4, portrait */
    object-fit: cover;
    border-radius: 8px;
    flex-shrink: 0;
  }

  @media (max-width: 480px) {
    img,
    .no-photo {
      width: 110px;
      height: 146px;
    }
  }

  .no-photo {
    display: flex;
    align-items: center;
    justify-content: center;
    background: var(--border);
    color: var(--text-muted);
    font-size: 1.3rem;
    font-weight: 600;
  }

  .content {
    min-width: 0; /* lets long text wrap inside the flex container */
    flex: 1;
  }

  .header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    margin-bottom: 0.8rem;
  }

  .logos {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    flex-shrink: 0;
  }

  .logo {
    width: 50px;
    height: 50px;
    object-fit: contain;
  }

  /* the former parties: black and white + faded — no longer current
     (same size; grayscale + opacity make the distinction) */
  .logo.former {
    filter: grayscale(1);
    opacity: 0.3;
  }

  h3 {
    font-size: 1.05rem;
  }

  /* the grid of fields: label | value */
  .fields {
    display: grid;
    grid-template-columns: max-content 1fr;
    gap: 0.25rem 0.7rem;
    font-size: 0.9rem;
    margin: 0;
  }

  dt {
    color: var(--text-muted);
    font-size: 0.78rem;
    text-transform: uppercase;
    letter-spacing: 0.02em;
    white-space: nowrap;
    padding-top: 0.05rem;
  }

  dd {
    margin: 0;
    word-break: break-word;
  }

  .short {
    font-weight: 600;
  }

  .long {
    color: var(--text-muted);
  }
  .long::before {
    content: '· ';
  }

  .none {
    color: var(--text-muted);
    font-style: italic;
  }

  /* the mandate shows only when they are no longer in the party they were
     elected with (moved to another one OR left for good) — notable information,
     the same in both cases */
  .mandate {
    color: #d9480f;
    font-weight: 700;
  }
  .mandate::before {
    content: '· ';
    color: var(--text-muted);
    font-weight: 400;
  }

  @media (prefers-color-scheme: dark) {
    .mandate {
      color: #ff922b;
    }
  }

  @media (max-width: 480px) {
    /* on mobile, the label above the value */
    .fields {
      grid-template-columns: 1fr;
      gap: 0.1rem;
    }
    dt {
      padding-top: 0.4rem;
    }
  }
</style>
