<script>
  import SearchBox from './SearchBox.svelte'
  import Card from './Card.svelte'

  let localities = $state([])
  let selected = $state(null)
  let data = $state(null)
  let error = $state(null)
  let loading = $state(false)
  let meta = $state(null)
  let logos = $state({}) // {party name -> logo path}

  async function load() {
    const r = await fetch('data/localitati.json')
    localities = await r.json()
    fetch('data/meta.json')
      .then((r) => (r.ok ? r.json() : null))
      .then((m) => (meta = m))
      .catch(() => {})
    fetch('data/sigle/manifest.json')
      .then((r) => (r.ok ? r.json() : {}))
      .then((s) => (logos = s))
      .catch(() => {})
    // restore the selection from the hash (#<siruta>) — links can be shared
    const siruta = parseInt(location.hash.slice(1), 10)
    if (siruta >= 0) {
      const loc = localities.find((l) => l.siruta === siruta)
      if (loc) select(loc)
    }
  }

  async function select(loc) {
    selected = loc
    location.hash = String(loc.siruta)
    // analytics: path = the hash (unique/siruta), readable title for filtering
    window.goatcounter?.count?.({
      path: location.pathname + location.hash,
      title: `${loc.nume} (${loc.judet})`,
    })
    error = null
    data = null
    loading = true
    try {
      const r = await fetch(`data/parlamentari/${loc.judet}.json`)
      if (!r.ok) throw new Error(`HTTP ${r.status}`)
      data = await r.json()
    } catch (e) {
      error = 'Nu am putut încărca datele. Încearcă din nou.'
    } finally {
      loading = false
    }
  }

  load()
</script>

<main>
  <header>
    <h1>Cine te reprezintă?</h1>
  </header>

  <SearchBox {localities} onselect={select} />

  {#if loading}
    <p class="status">Se încarcă…</p>
  {:else if error}
    <p class="status">{error}</p>
  {:else if data}
    <p class="constituency">
      Circumscripția nr. {data.circumscriptie.nr} — {data.circumscriptie.nume}
    </p>

    <section>
      <h2>Deputați</h2>
      <div class="list">
        {#each data.deputati as p}
          <Card {p} {logos} />
        {/each}
      </div>
    </section>

    <section>
      <h2>Senatori</h2>
      <div class="list">
        {#each data.senatori as p}
          <Card {p} {logos} />
        {/each}
      </div>
    </section>
  {/if}

  <footer>
    {#if data}
      <span>Actualizat: {data.actualizat}</span>
    {:else if meta}
      <span>Actualizat: {meta.actualizat?.slice(0, 10)}</span>
    {/if}
  </footer>
</main>

<style>
  main {
    max-width: 720px;
    margin: 0 auto;
    padding: 1.2rem 1rem 3rem;
  }

  header {
    text-align: center;
    padding: 2.2rem 0 1.4rem;
  }

  h1 {
    font-size: 1.7rem;
  }

  .status {
    text-align: center;
    color: var(--text-muted);
    padding: 2rem 0;
  }

  .constituency {
    color: var(--text-muted);
    font-size: 0.9rem;
    padding: 1.2rem 0 0.4rem;
  }

  section {
    margin-top: 1rem;
  }

  h2 {
    font-size: 1.15rem;
    margin-bottom: 0.6rem;
  }

  .list {
    display: grid;
    gap: 0.7rem;
  }

  footer {
    margin-top: 2.5rem;
    text-align: center;
    color: var(--text-muted);
    font-size: 0.8rem;
  }
</style>
