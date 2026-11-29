import '@refinitiv-ui/elements/loader'

// Register a product theme through Element Framework's v7 style registry.
window.dispatchEvent(new CustomEvent('ef.customStyles.define', {
  detail: {
    name: 'ef-loader',
    styles: `
    :host { --parts:dot; display:inline-flex; width:24px; height:24px }
    [part=dot] { display:block; box-sizing:border-box; width:24px; height:24px; border-radius:50%;
      border:2px solid var(--line); border-top-color:var(--accent); animation:desk-spin .75s linear infinite }
    @keyframes desk-spin { to { transform:rotate(360deg) } }
    @media (prefers-reduced-motion:reduce) { [part=dot] { animation:none } }
    `,
  },
}))
