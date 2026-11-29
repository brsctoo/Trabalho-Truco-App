ALTER TABLE Sala
    ADD COLUMN capacidade INTEGER NOT NULL DEFAULT 4 CHECK (capacidade IN (2, 4));

CREATE TRIGGER jogador_respeita_capacidade_sala
BEFORE INSERT ON Jogador
WHEN NEW.assento > (SELECT capacidade FROM Sala WHERE id = NEW.sala_id)
BEGIN
    SELECT RAISE(ABORT, 'Assento excede a capacidade da sala');
END;
