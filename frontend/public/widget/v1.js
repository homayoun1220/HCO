/*! HCO embed widget v1. Usage:
 *
 *   <script src="https://HCO-HOST/widget/v1.js" async></script>
 *   <div class="hco-widget" data-sitekey="site_..." data-identity="user-42"
 *        data-callback="onHuman" data-lang="en"></div>
 *
 * or from JS:  HCO.render(element, { sitekey, identity, lang, family,
 *                                   onSuccess(result), onError(info) })
 *
 * On success, result = { token, claims, expires_at }: a short-lived signed
 * attestation (EdDSA JWT). Your server must verify it (GET /v1/keys or
 * POST /v1/attestations/verify) and check `sub` == the identity and `aud` ==
 * your client id. If the element is inside a <form>, the token is also put in
 * a hidden input (name from data-input, default "hco_token").
 */
(function (root, factory) {
  var api = factory(root)
  if (typeof module === 'object' && module.exports) module.exports = api
  else if (root) root.HCO = api
})(typeof window !== 'undefined' ? window : this, function (win) {
  'use strict'

  var SOURCE = 'hco-widget'
  var VERSION = 1
  var script = win && win.document && win.document.currentScript
  var HCO_ORIGIN = script && script.src ? new URL(script.src).origin : null

  function randomId() {
    var bytes = new Uint8Array(12)
    win.crypto.getRandomValues(bytes)
    return 'w_' + Array.prototype.map.call(bytes, function (b) { return ('0' + b.toString(16)).slice(-2) }).join('')
  }

  function frameUrl(hcoOrigin, opts, parentOrigin, wid) {
    var q = new URLSearchParams({
      sitekey: opts.sitekey || '',
      identity: opts.identity || '',
      origin: parentOrigin,
      wid: wid,
      lang: opts.lang || 'en'
    })
    if (opts.family) q.set('family', opts.family)
    return hcoOrigin + '/embed?' + q.toString()
  }

  function accept(event, hcoOrigin, frameWindow, wid) {
    var d = event && event.data
    return !!(event && event.origin === hcoOrigin && event.source === frameWindow &&
      d && typeof d === 'object' && d.source === SOURCE && d.v === VERSION && d.wid === wid)
  }

  function render(el, opts) {
    opts = opts || {}
    var hcoOrigin = opts.hcoOrigin || HCO_ORIGIN
    if (!el || !hcoOrigin) throw new Error('HCO.render: missing element or HCO origin')
    var wid = randomId()
    var iframe = win.document.createElement('iframe')
    iframe.src = frameUrl(hcoOrigin, opts, win.location.origin, wid)
    iframe.title = opts.title || 'Human check'
    iframe.setAttribute('allow', '')
    iframe.setAttribute('referrerpolicy', 'origin')
    iframe.style.cssText = 'border:0;width:100%;max-width:420px;height:180px;border-radius:16px;color-scheme:dark;'
    el.innerHTML = ''
    el.appendChild(iframe)

    function onMessage(event) {
      if (!accept(event, hcoOrigin, iframe.contentWindow, wid)) return
      var d = event.data
      if (d.type === 'resize' && typeof d.height === 'number') {
        iframe.style.height = Math.min(Math.max(d.height, 72), 900) + 'px'
      } else if (d.type === 'success') {
        var result = { token: d.token, claims: d.claims, expires_at: d.expires_at }
        var form = el.closest && el.closest('form')
        if (form) {
          var name = opts.input || 'hco_token'
          var input = form.querySelector('input[name="' + name + '"]')
          if (!input) {
            input = win.document.createElement('input')
            input.type = 'hidden'
            input.name = name
            form.appendChild(input)
          }
          input.value = d.token
        }
        if (typeof opts.onSuccess === 'function') opts.onSuccess(result)
      } else if (d.type === 'error' && typeof opts.onError === 'function') {
        opts.onError({ reason: d.reason })
      } else if (d.type === 'ready' && typeof opts.onReady === 'function') {
        opts.onReady()
      }
    }
    win.addEventListener('message', onMessage)
    return {
      element: iframe,
      remove: function () {
        win.removeEventListener('message', onMessage)
        if (iframe.parentNode) iframe.parentNode.removeChild(iframe)
      }
    }
  }

  function autoRender() {
    var nodes = win.document.querySelectorAll('.hco-widget[data-sitekey]')
    Array.prototype.forEach.call(nodes, function (el) {
      if (el.getAttribute('data-hco-rendered')) return
      el.setAttribute('data-hco-rendered', '1')
      var cb = el.getAttribute('data-callback')
      render(el, {
        sitekey: el.getAttribute('data-sitekey'),
        identity: el.getAttribute('data-identity'),
        lang: el.getAttribute('data-lang') || undefined,
        family: el.getAttribute('data-family') || undefined,
        input: el.getAttribute('data-input') || undefined,
        onSuccess: cb && typeof win[cb] === 'function' ? win[cb] : undefined
      })
    })
  }

  if (win && win.document) {
    if (win.document.readyState === 'loading') win.document.addEventListener('DOMContentLoaded', autoRender)
    else autoRender()
  }

  return { render: render, version: VERSION, _frameUrl: frameUrl, _accept: accept }
})
