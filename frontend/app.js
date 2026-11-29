const app = document.querySelector("#app");
const aviso = document.querySelector("#aviso");
const estado = document.querySelector("#estado");
const sair = document.querySelector("#sair");
const apiBase = document.querySelector('meta[name="truco-api"]').content.replace(/\/$/, "");
const chaveSessao = "truco:acesso";
const naipes = { copas: "♥", ouros: "♦", espadas: "♠", paus: "♣" };
const propostas = { 3: "Truco", 6: "Seis", 9: "Nove", 12: "Doze" };

let sessao;
try { sessao = JSON.parse(sessionStorage.getItem(chaveSessao)); } catch { sessao = null; }
let sala = null;
let mesa = null;
let resultado = null;
let geracao = 0;
let ocupado = false;
let modo = new URLSearchParams(location.search).has("sala") ? "entrar" : "criar";
let capacidadeEscolhida = 4;
let assinatura = "";
let painelHistorico = false;

const esc = valor => String(valor ?? "").replace(/[&<>"']/g, letra => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[letra]);
const nome = assento => mesa?.participantes.find(j => j.assento === assento)?.apelido ?? "Jogador";
const pontos = (placar, dupla) => placar.find(item => item.dupla === dupla)?.pontos ?? 0;
const plural = (n, singular, plural) => n === 1 ? singular : plural;
const formato = capacidade => capacidade === 2 ? "Duelo 1x1" : "Duplas 2x2";
function lado(dupla, dados = mesa) {
  const membros = dados?.participantes.filter(j => j.dupla === dupla) ?? [];
  return membros.length === 1 ? membros[0].apelido : "Dupla " + dupla;
}
function modos() {
  return '<fieldset class="modo-grupo"><legend>Formato da partida</legend><div class="modo-opcoes">'+
    [[4,"Duplas 2x2","4 jogadores","♣"],[2,"Duelo 1x1","2 jogadores","♠"]].map(([n,titulo,descricao,simbolo]) =>
      '<label class="modo-opcao"><input type="radio" name="capacidade" value="'+n+'" data-foco="capacidade-'+n+'" '+
      (capacidadeEscolhida === n ? 'checked' : '')+'><span class="modo-icone" aria-hidden="true">'+simbolo+
      '</span><span><strong>'+titulo+'</strong><small>'+descricao+'</small></span></label>').join("")+'</div></fieldset>';
}

async function api(caminho, corpo, credencial = sessao?.credencial) {
  const headers = {};
  if (credencial) headers.Authorization = "Bearer " + credencial;
  const opcoes = { headers, signal: AbortSignal.timeout(8000) };
  if (corpo !== undefined) {
    opcoes.method = "POST";
    if (corpo !== null) {
      headers["Content-Type"] = "application/json";
      opcoes.body = JSON.stringify(corpo);
    }
  }
  let resposta;
  try { resposta = await fetch(apiBase + caminho, opcoes); }
  catch { throw new Error("Não consegui conectar à API. Confira se o servidor está rodando."); }
  const dados = await resposta.json().catch(() => null);
  if (!resposta.ok || !dados) {
    const erro = new Error(dados?.erro?.mensagem ?? "A API não respondeu como esperado. Tente novamente.");
    erro.codigo = dados?.erro?.codigo;
    throw erro;
  }
  return dados;
}

function informar(texto = "") {
  aviso.hidden = !texto;
  aviso.textContent = texto;
}

function guardar(acesso) {
  sessao = { codigo: acesso.sala.codigo, credencial: acesso.credencial };
  sessionStorage.setItem(chaveSessao, JSON.stringify(sessao));
  sala = acesso.sala;
  geracao++;
}

function limpar() {
  sessionStorage.removeItem(chaveSessao);
  sessao = sala = mesa = resultado = null;
  geracao++;
  painelHistorico = false;
  desenhar(true);
}

function carta(c, tamanho = "", jogavel = false, posicao = 0) {
  if (c.fechada) {
    const tag = jogavel ? "button" : "span";
    const acao = jogavel ? 'type="button" data-carta="'+Number(c.id)+'" data-foco="carta-'+Number(c.id)+'"' : 'role="img"';
    return '<'+tag+' class="carta '+tamanho+' fechada" '+acao+' aria-label="'+
      (jogavel ? 'Jogar carta fechada ' : 'Carta fechada ')+(posicao+1)+'"><span aria-hidden="true">♠</span></'+tag+'>';
  }
  const simbolo = naipes[c.naipe] ?? "♠";
  const cor = ["copas", "ouros"].includes(c.naipe) ? "vermelha" : "";
  const id = jogavel ? ' data-carta="' + Number(c.id) + '" data-foco="carta-' + Number(c.id) + '"' : "";
  const tag = jogavel ? "button" : "span";
  const label = esc(c.valor + " de " + c.naipe);
  return '<'+tag+' class="carta '+tamanho+' '+cor+'" '+(jogavel ? 'type="button" aria-label="Jogar '+label+'"' : 'role="img" aria-label="'+label+'"')+id+'>'+
    '<b aria-hidden="true">'+esc(c.valor)+'</b><i aria-hidden="true">'+simbolo+'</i><span aria-hidden="true">'+simbolo+'</span></'+tag+'>';
}

function entrada() {
  const convite = (new URLSearchParams(location.search).get("sala") ?? "").slice(0, 8);
  const duelo = capacidadeEscolhida === 2 && modo === "criar";
  return '<section class="hero'+(duelo ? ' hero-duelo' : '')+'"><div class="hero-texto">'+
    '<span class="sobretitulo">'+(modo === "entrar" ? 'MESA PRIVADA' : formato(capacidadeEscolhida))+'</span>' +
    (duelo ? '<h1>Frente a <em>frente.</em></h1><p>Um adversário, três cartas por mão. Quem chegar a 12 leva.</p>' :
      '<h1>A mesa é <em>de vocês.</em></h1><p>Reúna os jogadores e entre na disputa pelos 12 pontos.</p>') +
    '<div class="hero-detalhe" aria-hidden="true"><span>♠</span><span>♥</span><span>♣</span><span>♦</span></div></div>'+
    '<div class="hero-arte" aria-hidden="true"><span class="linha linha-a"></span><span class="linha linha-b"></span>'+
    '<div class="baralho"><div class="carta-costas"></div>'+carta({valor:"3",naipe:"espadas"},"decor frente-a")+carta({valor:"A",naipe:"copas"},"decor frente-b")+'</div></div></section>'+
    '<section class="acesso painel" aria-labelledby="titulo-acesso"><div class="acesso-intro"><h2 id="titulo-acesso">Bora jogar?</h2>'+
    '<p>Crie uma mesa privada ou use o código que recebeu.</p></div><div>'+
    '<div class="alternador" aria-label="Tipo de acesso"><button type="button" data-modo="criar" data-foco="modo-criar" aria-pressed="'+(modo === "criar")+'">Criar sala</button>'+
    '<button type="button" data-modo="entrar" data-foco="modo-entrar" aria-pressed="'+(modo === "entrar")+'">Entrar com código</button></div>'+
    '<form id="acesso-form"><div class="campos"><label>Seu apelido<input name="apelido" required maxlength="24" autocomplete="nickname" placeholder="Ex.: Ana"></label>'+
    (modo === "entrar" ? '<label>Código da sala<input name="codigo" required maxlength="8" minlength="8" autocapitalize="characters" spellcheck="false" value="'+esc(convite)+'" placeholder="Ex.: D70A3F29"></label>' : '')+
    '</div>'+(modo === "criar" ? modos() : '')+
    '<div class="acoes-acesso">' +
    '<button class="botao primario" type="submit">'+(modo === "criar" ? 'Criar minha sala' : 'Entrar na mesa')+' <span aria-hidden="true">→</span></button></div></form></div></section>';
}

function assento(j, n, eu, ativo = false) {
  return '<li class="assento'+(ativo ? ' ativo' : '')+(j ? '' : ' vago')+'"><span class="avatar">'+
    (j ? esc(j.apelido.slice(0, 1).toUpperCase()) : '＋')+'</span><div><strong>'+
    (j ? esc(j.apelido) : 'Lugar livre')+'</strong><small>'+
    (j ? [j.assento === eu ? "Você" : "", j.anfitriao ? "Anfitrião" : "", j.dupla ? "Dupla "+j.dupla : ""].filter(Boolean).join(" · ") || "Convidado" : 'Assento '+n)+
    '</small></div>'+(ativo ? '<span class="vez">Na vez</span>' : '')+'</li>';
}

function espera() {
  const capacidade = sala.capacidade ?? 4;
  const jogadores = Array.from({length:capacidade}, (_, i) => assento(sala.participantes.find(j => j.assento === i+1), i+1, sala.eu.assento)).join("");
  return '<section class="cabecalho-estado capa-sala '+(capacidade === 2 ? 'duelo' : 'duplas')+'"><div><span class="sobretitulo">'+
    formato(capacidade)+'</span><h1>'+ (capacidade === 2 ? 'Prepare o duelo' : 'Prepare a mesa')+'</h1>' +
    '<p>Compartilhe o convite para preencher a mesa.</p></div><span class="etiqueta">'+(capacidade-sala.vagas)+' de '+capacidade+' na mesa</span></section>'+
    '<div class="grade-espera"><section class="painel lista"><h2>Jogadores</h2><ol>'+jogadores+'</ol>'+
    (sala.eu.anfitriao ? '<button type="button" class="botao primario" data-acao="iniciar" data-foco="iniciar" '+(sala.vagas ? 'disabled' : '')+'>Iniciar partida <span aria-hidden="true">→</span></button>' : '<p class="muted">O anfitrião inicia a partida.</p>')+
    (sala.eu.anfitriao && sala.vagas ? '<p class="muted">Falta'+(sala.vagas === 1 ? '' : 'm')+' '+sala.vagas+' '+plural(sala.vagas,"jogador","jogadores")+'.</p>' : '')+
    '</section><section class="convite"><span class="sobretitulo">CONVIDE OS AMIGOS</span><h2>Código da sala</h2><code>'+esc(sala.codigo)+'</code>'+
    '<button type="button" class="botao botao-claro" data-acao="copiar" data-foco="copiar">Copiar convite</button></section></div>';
}

function placar(dados) {
  return '<div class="placar" aria-label="Placar">'+[1,2].map(dupla =>
    '<div><span>'+esc(lado(dupla,dados))+'</span><strong>'+pontos(dados.placar,dupla)+'</strong></div>'
  ).join('<span class="traco" aria-hidden="true">×</span>')+'</div>';
}

function resumoMao(mao) {
  if (!mao || mao.estado === "ativa") return "";
  if (mao.estado === "empatada") return "Mão "+mao.numero+" empatada. Sem pontos.";
  if (mao.vencedora == null) return "";
  const valor = mao.valor_aceito;
  return lado(mao.vencedora)+" venceu a mão "+mao.numero+" e ganhou "+valor+" "+plural(valor,"ponto","pontos")+".";
}

function resumoRodada(rodada) {
  if (!rodada || rodada.estado === "aberta") return "";
  if (rodada.estado === "empatada") return "Rodada "+rodada.numero+" empatada.";
  return rodada.vencedora == null ? "" : lado(rodada.vencedora)+" venceu a rodada "+rodada.numero+".";
}

function avisosDaMesa(mao, rodada) {
  if (!mao && !rodada) return "";
  return '<section class="desfechos" aria-label="Últimos resultados">'+
    (mao ? '<article><span>Mão anterior</span><strong>'+esc(mao)+'</strong></article>' : '')+
    (rodada ? '<article><span>Última rodada</span><strong>'+esc(rodada)+'</strong></article>' : '')+'</section>';
}

function rodadas(mao) {
  return mao.rodadas.map(r => '<div class="rodada-historico"><strong>Rodada '+r.numero+' · '+
    (r.vencedora ? esc(lado(r.vencedora)) : r.estado === "empatada" ? 'Empate' : 'Interrompida')+'</strong>'+
    (r.jogadas.length ? '<ul>'+r.jogadas.map(j => '<li>'+esc(nome(j.assento))+': '+carta(j.carta,"mini")+'</li>').join("")+'</ul>' : '')+'</div>').join("");
}

function jogo() {
  const {mao, pedido_pendente: pedido, acoes} = mesa;
  const rodada = mao.rodadas.at(-1);
  const escura = mesa.mao_escura === true;
  const valorPedido = escura ? null : (acoes.valor_pedido_disponivel ?? (acoes.pedir_truco ? 3 : null));
  const mensagens = pedido ? (acoes.respostas.length ? "Sua resposta ao pedido" : "Aguardando "+lado(pedido.desafiada)) :
    mesa.turno === mesa.eu.assento ? "Sua vez de jogar" : "Vez de "+nome(mesa.turno);
  const desfechoMao = resumoMao(mesa.mao_anterior);
  const ultimaRodada = mao.rodadas.findLast(r => r.estado !== "aberta") ??
    mesa.mao_anterior?.rodadas.findLast(r => r.estado !== "aberta");
  const jogadores = [...mesa.participantes];
  const capacidade = mesa.capacidade ?? 4;
  const deslocamentos = capacidade === 2 ? [1, null, null, 0] : [2, 1, 3, 0];
  const posicao = deslocamentos.map(offset => offset === null
    ? null : jogadores.find(j => j.assento === ((mesa.eu.assento-1+offset)%capacidade)+1));
  const lugares = posicao.map((j,i) => {
    if (!j) return "";
    const jogada = rodada?.jogadas.find(item => item.assento === j.assento);
    return '<div class="lugar p'+i+(mesa.turno === j.assento && !pedido ? ' da-vez' : '')+'"><span class="nome-mesa">'+esc(j.apelido)+(j.assento === mesa.eu.assento ? ' · você' : '')+'</span>'+
      (jogada ? carta(jogada.carta,"na-mesa") : '<div class="espaco-carta" aria-hidden="true"></div>')+'</div>';
  }).join("");
  const respostas = { aceitar: "Aceitar", correr: "Correr", aumentar: "Pedir "+(propostas[acoes.proximo_aumento] ?? "") };
  return '<section class="cabecalho-estado cabecalho-mesa '+(capacidade === 2 ? 'duelo' : 'duplas')+'"><div><span class="sobretitulo">'+formato(capacidade)+' · Sala '+esc(mesa.codigo_sala)+'</span><h1>'+esc(mensagens)+'</h1>'+
    '<p>Mão '+mao.numero+' · Rodada '+(rodada?.numero ?? 1)+' de 3 · Valendo '+mao.valor_aceito+'</p></div>'+placar(mesa)+'</section>'+avisosDaMesa(desfechoMao,resumoRodada(ultimaRodada))+
    (escura ? '<section class="faixa-escura"><strong>Mão na escura · 11 a 11</strong><p>A mão vale um ponto e a vira fica visível. Escolha uma carta fechada na sua vez. Truco e aumentos estão desativados.</p></section>' : '')+
    '<div class="grade-jogo"><div><section class="feltro feltro-'+capacidade+'" aria-label="'+formato(capacidade)+'">'+lugares+
    '<div class="vira"><span>Vira</span>'+carta(mao.vira,"na-mesa")+'<small>Manilha: '+esc(mao.manilha)+'</small></div></section>'+
    '<section class="painel mao"><div><h2>Suas cartas</h2><p class="muted">'+(acoes.jogar ? 'Escolha uma carta para jogar.' : pedido ? 'A mesa está pausada.' : 'Aguarde sua vez.')+'</p></div>'+
    '<div class="cartas-mao">'+(mesa.cartas.map((c,i) => carta(c,"na-mao",acoes.jogar,i)).join("") || '<span class="muted">Sem cartas nesta mão.</span>')+'</div></section></div>'+
    '<aside class="lateral">'+(pedido ? '<section class="painel pedido"><span class="sobretitulo">PEDIDO PENDENTE</span><h2>'+esc(propostas[pedido.valor_proposto] ?? pedido.valor_proposto)+'</h2>'+
    '<p>'+esc(lado(pedido.autora))+' propôs '+pedido.valor_proposto+'. A mão já vale '+mao.valor_aceito+'.</p>'+
    '<div class="respostas">'+acoes.respostas.map(r => '<button type="button" class="botao '+(r === "aceitar" ? 'primario' : '')+'" data-resposta="'+r+'" data-foco="resposta-'+r+'">'+esc(respostas[r])+'</button>').join("")+'</div></section>' :
    (valorPedido ? '<section class="painel pedido"><h2>Vale '+mao.valor_aceito+'</h2><button type="button" class="botao primario" data-acao="truco" data-foco="truco">Pedir '+esc(propostas[valorPedido])+'</button></section>' : ''))+
    '<section class="painel lista"><h2>Na mesa</h2><ol>'+jogadores.map(j => assento(j,j.assento,mesa.eu.assento,mesa.turno === j.assento && !pedido)).join("")+'</ol></section>'+
    (mao.rodadas.length > 1 || mesa.mao_anterior ? '<details class="painel historico" '+(painelHistorico ? 'open' : '')+'><summary data-foco="historico">Histórico de rodadas</summary>'+
    (mao.rodadas.length > 1 ? '<h3>Mão atual</h3>'+rodadas({...mao,rodadas:mao.rodadas.slice(0,-1)}) : '')+
    (mesa.mao_anterior ? '<h3>Mão anterior</h3>'+rodadas(mesa.mao_anterior) : '')+'</details>' : '')+'</aside></div>';
}

function fim() {
  const dados = resultado ?? mesa;
  const dupla = dados.vencedora;
  const capacidade = mesa?.capacidade ?? dados.participantes.length;
  const ultimaMao = mesa ? resumoMao(mesa.mao.estado === "ativa" ? mesa.mao_anterior : mesa.mao) : "";
  return '<section class="fim '+(capacidade === 2 ? 'duelo' : 'duplas')+'"><span class="sobretitulo">'+formato(capacidade)+' · Resultado final</span><div class="trofeu" aria-hidden="true">♛</div>'+
    '<h1>'+esc(lado(dupla,dados))+' venceu!</h1>'+
    (capacidade === 4 ? '<p>'+dados.participantes.filter(j => j.dupla === dupla).map(j => esc(j.apelido)).join(' e ')+'</p>' : '')+
    (ultimaMao ? '<p class="ultima-mao">'+esc(ultimaMao)+'</p>' : '')+placar(dados)+'<button type="button" class="botao primario" data-acao="inicio" data-foco="inicio">Voltar ao início <span aria-hidden="true">→</span></button></section>';
}

function desenhar(forcar = false) {
  const foco = document.activeElement?.dataset.foco;
  const apelido = app.querySelector('input[name="apelido"]')?.value;
  const vista = !sessao ? "entrada" : resultado || mesa?.estado === "encerrada" ? "fim" : mesa ? "jogo" : sala ? "espera" : "carregando";
  const anterior = app.dataset.vista;
  const proxima = JSON.stringify([vista, modo, vista === "espera" ? sala : mesa, resultado]);
  if (!forcar && proxima === assinatura) return;
  assinatura = proxima;
  app.dataset.vista = vista;
  sair.hidden = !sessao || vista === "fim";
  app.innerHTML = ({ entrada, espera, jogo, fim, carregando: () => '<p class="painel lista">Carregando sua mesa…</p>' })[vista]();
  if (apelido !== undefined && vista === "entrada") app.querySelector('input[name="apelido"]').value = apelido;
  const alvo = foco && app.querySelector('[data-foco="'+CSS.escape(foco)+'"]');
  if (alvo && !alvo.disabled) alvo.focus({preventScroll:true});
  else if ((anterior && anterior !== vista) || foco) {
    const titulo = app.querySelector("h1");
    if (titulo) { titulo.tabIndex = -1; titulo.focus({preventScroll:true}); }
  }
  if (vista === "jogo") {
    const status = app.querySelector("h1").textContent + ". Mão " + mesa.mao.numero + ", rodada " + (mesa.mao.rodadas.at(-1)?.numero ?? 1) + ". " +
      (mesa.mao_escura ? "Mão na escura. " : "") +
      (resumoMao(mesa.mao_anterior) || resumoRodada(mesa.mao.rodadas.findLast(r => r.estado !== "aberta")));
    if (estado.textContent !== status) estado.textContent = status;
  } else if (vista === "espera") {
    const capacidade = sala.capacidade ?? 4;
    const status = (capacidade-sala.vagas) + " de " + capacidade + " jogadores na mesa.";
    if (estado.textContent !== status) estado.textContent = status;
  } else estado.textContent = "";
}

function aplicarMesa(nova) {
  if (!mesa || nova.versao >= mesa.versao) {
    if (mesa && nova.mao.numero !== mesa.mao.numero) painelHistorico = false;
    mesa = nova;
  }
}

async function sincronizar(atual = geracao) {
  if (!sessao || resultado) return;
  if (!mesa) {
    const dados = await api("/salas/"+encodeURIComponent(sessao.codigo));
    if (atual !== geracao) return;
    sala = dados;
    if (!sala.partida_id) return;
  }
  if (mesa?.estado !== "encerrada") {
    const atualizada = await api("/partidas/"+(mesa?.partida_id ?? sala.partida_id)+"/mesa");
    if (atual !== geracao) return;
    aplicarMesa(atualizada);
  }
  if (mesa.estado === "encerrada") {
    const final = await api("/partidas/"+mesa.partida_id+"/resultado");
    if (atual === geracao) resultado = final;
  }
}

async function executar(funcao, elemento) {
  if (ocupado) return;
  ocupado = true;
  elemento?.setAttribute("aria-busy", "true");
  if (elemento) informar();
  try { await funcao(); }
  catch (erro) {
    if (erro.codigo === "credencial_invalida" || erro.codigo === "fora_da_sala") limpar();
    if (["versao_desatualizada","pedido_resolvido"].includes(erro.codigo)) await sincronizar().catch(() => {});
    informar(erro.message);
  } finally {
    ocupado = false;
    elemento?.removeAttribute("aria-busy");
    desenhar();
  }
}

async function atualizar() {
  const atual = geracao;
  if (!ocupado && sessao && !resultado) {
    try {
      await sincronizar(atual);
      if (atual === geracao && !ocupado) desenhar();
    } catch (erro) {
      if (atual === geracao && !ocupado) {
        if (["credencial_invalida","fora_da_sala"].includes(erro.codigo)) limpar();
        informar(erro.message);
      }
    }
  }
  setTimeout(atualizar, 1200);
}

app.addEventListener("change", evento => {
  if (evento.target.name === "capacidade") {
    capacidadeEscolhida = Number(evento.target.value);
    desenhar(true);
  }
});

app.addEventListener("submit", evento => {
  if (evento.target.id !== "acesso-form") return;
  evento.preventDefault();
  const form = new FormData(evento.target);
  const apelido = form.get("apelido").trim();
  const codigo = String(form.get("codigo") ?? "").trim().toUpperCase();
  if (!apelido) { informar("Digite seu apelido."); return; }
  const caminho = modo === "criar" ? "/salas" : "/salas/"+encodeURIComponent(codigo)+"/jogadores";
  executar(async () => {
    const capacidade = Number(form.get("capacidade")) || capacidadeEscolhida;
    const corpo = modo === "criar" && capacidade === 2 ? {apelido, capacidade: 2} : {apelido};
    guardar(await api(caminho,corpo,null));
    await sincronizar();
  }, evento.submitter);
});

app.addEventListener("toggle", evento => {
  if (evento.target.matches(".historico") && evento.target.isConnected) painelHistorico = evento.target.open;
}, true);

app.addEventListener("click", evento => {
  const botao = evento.target.closest("button");
  if (!botao) return;
  const {modo: novoModo, acao, carta: cartaId, resposta} = botao.dataset;
  if (novoModo && novoModo !== modo && !ocupado) { modo = novoModo; informar(); desenhar(); }
  if (acao === "inicio") { informar(); limpar(); return; }
  if (acao === "copiar") {
    executar(async () => {
      const link = new URL(location.href);
      link.search = "";
      link.searchParams.set("sala", sala.codigo);
      try { await navigator.clipboard.writeText(link.href); }
      catch { throw new Error("Não foi possível copiar. Compartilhe o código "+sala.codigo+"."); }
      estado.textContent = "Convite copiado.";
      botao.textContent = "Convite copiado";
      setTimeout(() => { if (botao.isConnected) botao.textContent = "Copiar convite"; }, 2000);
    }, botao);
  }
  if (acao === "iniciar") executar(async () => {
    aplicarMesa(await api("/salas/"+encodeURIComponent(sala.codigo)+"/partida", null));
    window.scrollTo(0, 0);
  }, botao);
  if (cartaId || resposta || acao === "truco") executar(async () => {
    const raiz = "/partidas/"+mesa.partida_id;
    const corpo = {versao: mesa.versao};
    let rota = "/pedidos";
    if (cartaId) { rota = "/jogadas"; corpo.carta_id = Number(cartaId); }
    if (resposta) { rota += "/"+mesa.pedido_pendente.id+"/respostas"; corpo.resposta = resposta; }
    aplicarMesa(await api(raiz+rota, corpo));
    if (mesa.estado === "encerrada") await sincronizar();
  }, botao);
});

sair.addEventListener("click", () => {
  if (!ocupado && confirm("Sair desta mesa neste navegador? A vaga continua reservada na partida.")) {
    informar();
    limpar();
  }
});

desenhar();
atualizar();

