CREATE TABLE Sala (
    id INTEGER PRIMARY KEY,
    codigo TEXT NOT NULL UNIQUE,
    estado TEXT NOT NULL DEFAULT 'espera'
        CHECK (estado IN ('espera', 'em_jogo', 'encerrada'))
);

CREATE TABLE Jogador (
    id INTEGER PRIMARY KEY,
    sala_id INTEGER NOT NULL REFERENCES Sala(id),
    dupla_id INTEGER REFERENCES Dupla(id),
    apelido TEXT NOT NULL,
    assento INTEGER NOT NULL CHECK (assento IN (1, 2, 3, 4)),
    anfitriao INTEGER NOT NULL DEFAULT 0 CHECK (anfitriao IN (0, 1)),
    hash_acesso TEXT NOT NULL,
    UNIQUE (sala_id, assento),
    UNIQUE (sala_id, apelido)
);

CREATE TABLE Partida (
    id INTEGER PRIMARY KEY,
    sala_id INTEGER NOT NULL UNIQUE REFERENCES Sala(id),
    vencedor_id INTEGER REFERENCES Dupla(id),
    jogador_turno_id INTEGER REFERENCES Jogador(id),
    estado TEXT NOT NULL DEFAULT 'ativa' CHECK (estado IN ('ativa', 'encerrada')),
    versao INTEGER NOT NULL DEFAULT 0 CHECK (typeof(versao) = 'integer' AND versao >= 0),
    CHECK ((estado = 'encerrada') = (vencedor_id IS NOT NULL)),
    CHECK (estado <> 'encerrada' OR jogador_turno_id IS NULL)
);

CREATE TABLE Dupla (
    id INTEGER PRIMARY KEY,
    partida_id INTEGER NOT NULL REFERENCES Partida(id),
    numero INTEGER NOT NULL CHECK (numero IN (1, 2)),
    pontos INTEGER NOT NULL DEFAULT 0 CHECK (typeof(pontos) = 'integer' AND pontos >= 0),
    UNIQUE (partida_id, numero)
);

CREATE TABLE Carta (
    id INTEGER PRIMARY KEY,
    valor TEXT NOT NULL CHECK (valor IN ('4', '5', '6', '7', 'Q', 'J', 'K', 'A', '2', '3')),
    naipe TEXT NOT NULL CHECK (naipe IN ('paus', 'copas', 'espadas', 'ouros')),
    UNIQUE (valor, naipe)
);

CREATE TABLE Mao (
    id INTEGER PRIMARY KEY,
    partida_id INTEGER NOT NULL REFERENCES Partida(id),
    vira_id INTEGER NOT NULL REFERENCES Carta(id),
    vencedora_id INTEGER REFERENCES Dupla(id),
    numero INTEGER NOT NULL CHECK (typeof(numero) = 'integer' AND numero >= 1),
    assento_abertura INTEGER NOT NULL CHECK (assento_abertura IN (1, 2, 3, 4)),
    valor_aceito INTEGER NOT NULL DEFAULT 1 CHECK (valor_aceito IN (1, 3, 6, 9, 12)),
    estado TEXT NOT NULL DEFAULT 'ativa' CHECK (estado IN ('ativa', 'vencida', 'empatada')),
    UNIQUE (partida_id, numero),
    CHECK ((estado = 'vencida') = (vencedora_id IS NOT NULL))
);

CREATE TABLE Distribuicao (
    id INTEGER PRIMARY KEY,
    mao_id INTEGER NOT NULL REFERENCES Mao(id),
    jogador_id INTEGER NOT NULL REFERENCES Jogador(id),
    carta_id INTEGER NOT NULL REFERENCES Carta(id),
    UNIQUE (mao_id, carta_id)
);

CREATE TABLE Rodada (
    id INTEGER PRIMARY KEY,
    mao_id INTEGER NOT NULL REFERENCES Mao(id),
    vencedora_id INTEGER REFERENCES Dupla(id),
    numero INTEGER NOT NULL CHECK (numero IN (1, 2, 3)),
    estado TEXT NOT NULL DEFAULT 'aberta' CHECK (estado IN ('aberta', 'vencida', 'empatada')),
    assento_abertura INTEGER NOT NULL CHECK (assento_abertura IN (1, 2, 3, 4)),
    UNIQUE (mao_id, numero),
    CHECK ((estado = 'vencida') = (vencedora_id IS NOT NULL))
);

CREATE TABLE Jogada (
    id INTEGER PRIMARY KEY,
    rodada_id INTEGER NOT NULL REFERENCES Rodada(id),
    distribuicao_id INTEGER NOT NULL UNIQUE REFERENCES Distribuicao(id),
    ordem INTEGER NOT NULL CHECK (ordem IN (1, 2, 3, 4)),
    UNIQUE (rodada_id, ordem)
);

CREATE TABLE Pedido (
    id INTEGER PRIMARY KEY,
    mao_id INTEGER NOT NULL REFERENCES Mao(id),
    autora_id INTEGER NOT NULL REFERENCES Dupla(id),
    desafiada_id INTEGER NOT NULL REFERENCES Dupla(id),
    respondente_id INTEGER REFERENCES Jogador(id),
    valor_anterior INTEGER NOT NULL,
    valor_proposto INTEGER NOT NULL,
    resposta TEXT CHECK (resposta IN ('aceitar', 'correr', 'aumentar')),
    estado TEXT NOT NULL DEFAULT 'pendente' CHECK (estado IN ('pendente', 'resolvido')),
    CHECK (autora_id <> desafiada_id),
    CHECK (
        (valor_anterior = 1 AND valor_proposto = 3)
        OR (valor_anterior = 3 AND valor_proposto = 6)
        OR (valor_anterior = 6 AND valor_proposto = 9)
        OR (valor_anterior = 9 AND valor_proposto = 12)
    ),
    CHECK (valor_proposto <> 12 OR resposta <> 'aumentar'),
    CHECK (
        (estado = 'pendente' AND resposta IS NULL AND respondente_id IS NULL)
        OR (estado = 'resolvido' AND resposta IS NOT NULL AND respondente_id IS NOT NULL)
    )
);

CREATE UNIQUE INDEX pedido_um_pendente_por_mao ON Pedido (mao_id) WHERE estado = 'pendente';
