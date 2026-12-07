// Login: destranca no navegador só os dados do grupo do usuário (ver ferramentas/gerar_acesso.py).
(function () {
  var A = window.ACESSO, enc = new TextEncoder(), dec = new TextDecoder();
  var form = document.getElementById("login"), erro = document.getElementById("login-erro"), botao = form.querySelector("button");
  var CHAVE_SESSAO = "painel-frotas-sessao";

  function bin(b64) { var s = atob(b64), u = new Uint8Array(s.length); for (var i = 0; i < s.length; i++) u[i] = s.charCodeAt(i); return u; }
  function b64(buf) { return btoa(String.fromCharCode.apply(null, new Uint8Array(buf))); }
  function hex(buf) { return Array.prototype.map.call(new Uint8Array(buf), function (b) { return (b < 16 ? "0" : "") + b.toString(16); }).join(""); }
  function normaliza(s) { return s.normalize("NFC").trim().toLowerCase(); }
  function abrir(chave, blob, aad) {
    return crypto.subtle.decrypt({ name: "AES-GCM", iv: bin(blob.iv), additionalData: enc.encode(aad) }, chave, bin(blob.ct));
  }
  function aes(raw) { return crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["decrypt"]); }

  // Pacote privado (nomes de colaboradores, aba Indicadores, 03/12/2026): só abre com a chave embrulhada na senha de quem tem "in".
  function abrirPrivado(pk) {
    if (!pk || !A.privado) return Promise.resolve(null);
    return aes(pk).then(function (k) { return abrir(k, A.privado, "privado"); }).then(function (b) { return JSON.parse(dec.decode(b)); }, function () { return null; });
  }
  // Nomes abreviados do motor ligado parado (07/12/2026): pacote "nomes", só de quem tem u.nk (flag fp).
  function abrirNomes(nk) {
    if (!nk || !A.nomes) return Promise.resolve(null);
    return aes(nk).then(function (k) { return abrir(k, A.nomes, "nomes"); }).then(function (b) { return JSON.parse(dec.decode(b)); }, function () { return null; });
  }
  function entrarComChave(gid, raw, nome, pk, nk) {
    return Promise.all([aes(raw).then(function (k) { return abrir(k, A.grupos[gid], "dados:" + gid); }), abrirPrivado(pk), abrirNomes(nk)]).then(function (res) {
      var buf = res[0], D = JSON.parse(dec.decode(buf));
      if (res[1]) D.privado = res[1];
      if (res[2]) D.nomes = res[2];
      document.getElementById("acesso").hidden = true;
      document.getElementById("app").hidden = false;
      document.getElementById("quem").hidden = false;
      document.getElementById("quem-nome").textContent = nome;
      document.getElementById("quem-escopo").textContent = D.escopo === "todos" ? "Todos os processos" : D.escopo.length === 1 ? "Processo: " + nomeProc(D, D.escopo[0]) : D.escopo.length + " processos";
      saudar(nome, D);
      var at = document.getElementById("atualizado"), u = D.atualizacao;
      if (at && (u || A.gerado)) {
        at.hidden = false;
        at.textContent = "Última atualização: " + (u ? u.quando + (u.quem ? (/^atualiza/i.test(u.quem) ? " · " + u.quem : " por " + u.quem) : "") : A.gerado);
        if (u && u.feito && u.feito.length) at.title = "Atualizado: " + u.feito.join(", ");
      }
      window.iniciarPainel(D);
    });
  }
  // "Bom dia" até 11:59, "Boa tarde" até 17:59, "Boa noite" no resto; muda sozinha com o relógio.
  function saudar(nome, D) {
    var el = document.getElementById("saudacao");
    var procs = D.escopo === "todos" ? null : D.escopo.map(function (k) { return nomeProc(D, k); });
    var txt = !procs ? "Você tem acesso a todos os processos."
      : procs.length === 1 ? "Seu processo é: <b>" + esc(procs[0]) + "</b>"
      : "Seus processos são: <b>" + procs.slice(0, -1).map(esc).join("</b>, <b>") + "</b> e <b>" + esc(procs[procs.length - 1]) + "</b>";
    function pinta() {
      var h = new Date().getHours(), oi = h >= 5 && h < 12 ? "Bom dia" : h >= 12 && h < 18 ? "Boa tarde" : "Boa noite";
      var html = '<strong>' + oi + ", " + esc(nome) + "!</strong> <span>" + txt + "</span>";
      if (el.innerHTML !== html) el.innerHTML = html;
    }
    pinta();
    setInterval(pinta, 60000);
  }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function nomeProc(D, k) {
    var nomes = [];
    if (D.comportamento) Object.keys(D.comportamento.frotas).forEach(function (f) { nomes.push(D.comportamento.frotas[f].processo); });
    if (D.motorOcioso) D.motorOcioso.veiculos.forEach(function (v) { nomes.push(v.processo); });
    if (D.permanencia) Object.keys(D.permanencia.veiculos).forEach(function (f) { nomes.push(D.permanencia.veiculos[f].processo); });
    return nomes.filter(function (x) { return x.toLowerCase() === k; })[0] || k.toUpperCase();
  }


  // Botão "Atualizar dados" (painel-atualizar.js): só para quem tem ATUALIZA=SIM na planilha de cadastros.
  function botaoAtualizar(token, nome) { if (token && window.painelAtualizar) window.painelAtualizar(token, nome); }

  function sessao(v) {
    try { if (v === undefined) return JSON.parse(sessionStorage.getItem(CHAVE_SESSAO)); if (v) sessionStorage.setItem(CHAVE_SESSAO, JSON.stringify(v)); else sessionStorage.removeItem(CHAVE_SESSAO); } catch (e) { return null; }
  }

  if (!A || !window.crypto || !crypto.subtle) {
    erro.textContent = !A ? "Os dados de acesso não carregaram. Atualize a página." : "Este navegador não suporta o login seguro. Use Chrome, Edge ou Firefox atualizados.";
    botao.disabled = true;
    return;
  }

  // Continua logado ao atualizar a página (só nesta aba; some ao fechar o navegador).
  var s = sessao();
  if (s && A.grupos[s.g]) { window.painelAp = !!s.ap; window.painelDv = !!s.dv; window.painelFp = !!s.fp; window.painelIn = !!s.in; }
  if (s && A.grupos[s.g]) entrarComChave(s.g, bin(s.k), s.n, s.p ? bin(s.p) : null, s.m ? bin(s.m) : null).then(function () { botaoAtualizar(s.t, s.n); }).catch(function () { sessao(null); });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var usuario = form.usuario.value, senha = form.senha.value;
    if (!usuario.trim() || !senha) { erro.textContent = "Preencha usuário e senha."; return; }
    erro.textContent = ""; botao.disabled = true; botao.textContent = "Verificando…";
    var uid, u, raw, token, pk, nk;
    crypto.subtle.digest("SHA-256", enc.encode("painel-frotas:" + normaliza(usuario))).then(function (h) {
      uid = hex(h); u = A.usuarios[uid];
      if (!u) throw new Error("x");
      return crypto.subtle.importKey("raw", enc.encode(senha.normalize("NFC").trim()), "PBKDF2", false, ["deriveKey"]);
    }).then(function (base) {
      return crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: bin(u.sal), iterations: A.iter }, base, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
    }).then(function (kek) {
      // Usuário autorizado a atualizar: destranca também o token do botão "Atualizar dados".
      var tok = u.t ? abrir(kek, u.t, "token:" + uid).then(function (b) { return dec.decode(b); }, function () { return ""; }) : Promise.resolve("");
      var pkp = u.pk ? abrir(kek, u.pk, "pk:" + uid).then(function (b) { return new Uint8Array(b); }, function () { return null; }) : Promise.resolve(null);
      var nkp = u.nk ? abrir(kek, u.nk, "nk:" + uid).then(function (b) { return new Uint8Array(b); }, function () { return null; }) : Promise.resolve(null);
      return Promise.all([abrir(kek, u, "chave:" + uid), tok, pkp, nkp]);
    }).then(function (res) {
      raw = new Uint8Array(res[0]); token = res[1]; pk = res[2]; nk = res[3];
      window.painelAp = !!u.ap; // vê a aba Apresentação
      window.painelDv = !!u.dv; // vê as divergências ocorrências × tratativas
      window.painelFp = !!u.fp; // vê as 3 frotas que mais ficaram em cada local de parada (Resumo)
      window.painelIn = !!u.in; // vê a aba Indicadores
      return entrarComChave(u.g, raw, usuario.trim(), pk, nk);
    }).then(function () {
      sessao({ g: u.g, k: b64(raw), n: usuario.trim(), t: token || undefined, ap: u.ap ? 1 : undefined, dv: u.dv ? 1 : undefined, fp: u.fp ? 1 : undefined, in: u.in ? 1 : undefined, p: pk ? b64(pk) : undefined, m: nk ? b64(nk) : undefined });
      botaoAtualizar(token, usuario.trim());
      form.reset();
    }).catch(function () {
      erro.textContent = "Usuário ou senha incorretos.";
      form.senha.value = ""; form.senha.focus();
    }).then(function () { botao.disabled = false; botao.textContent = "Entrar"; });
  });

  document.getElementById("sair").addEventListener("click", function () {
    sessao(null);
    location.href = location.pathname;
  });
})();
