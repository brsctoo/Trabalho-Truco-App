WITH
    valores(valor) AS (VALUES ('4'), ('5'), ('6'), ('7'), ('Q'), ('J'), ('K'), ('A'), ('2'), ('3')),
    naipes(naipe) AS (VALUES ('paus'), ('copas'), ('espadas'), ('ouros'))
INSERT INTO Carta (valor, naipe)
SELECT valor, naipe FROM valores CROSS JOIN naipes;
