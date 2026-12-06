"""Alertas por issue de GitHub: lógica de abrir / actualizar / comentar / cerrar con una API simulada (sin red)."""
from jobs import alerts as A


def src(id, name, stale, cad=15, live=True, err=None):
    return dict(id=id, name=name, live=live, stale_minutes=stale, cadence_min=cad, last_error=err, runs_ok_24h=3, runs_24h=30)


class FakeGH:
    def __init__(self):
        self.issues, self.comments, self.n = [], [], 0

    def call(self, method, path, **kw):
        if method == "GET" and path == "/issues":
            return [i for i in self.issues if i["state"] == "open"]
        if method == "POST" and path == "/labels":
            return None
        if method == "POST" and path == "/issues":
            self.n += 1
            i = dict(number=self.n, state="open", **{k: kw["json"][k] for k in ("title", "body")})
            self.issues.append(i)
            return i
        num = int(path.split("/")[2])
        i = next(x for x in self.issues if x["number"] == num)
        if method == "PATCH":
            i.update({k: v for k, v in kw["json"].items() if k in ("title", "body", "state")})
        elif method == "POST":
            self.comments.append((num, kw["json"]["body"]))


def test_detecta_fuentes_atrasadas_con_umbral_holgado_y_sin_captura_nunca():
    s = dict(sources=[src("a", "A", 30), src("b", "B", 300), src("c", "C", None), src("d", "D", 500, cad=180), src("e", "E", 9999, live=False),
                      src("f", "F", 800, cad=180)])
    ids = [p["id"] for p in A.find_problems(s)]
    assert ids == ["b", "c", "f"]  # D (500 min con ciclo de 3 h) aun no; E no es en vivo; F (> 4 ciclos) si


def test_ciclo_de_vida_del_issue_crear_actualizar_comentar_y_cerrar():
    gh = FakeGH()
    p1 = [dict(id="b", name="B", minutes=300, error="HTTP 403", runs="3/30")]
    assert A.sync(gh, p1, "t1") == "creado" and len(gh.issues) == 1 and "B" in gh.issues[0]["body"] and "403" in gh.issues[0]["body"]
    assert A.sync(gh, p1, "t1") == "sin cambios" and gh.comments == []  # mismo problema: ni issue nuevo ni comentarios
    p1b = [dict(p1[0], minutes=420)]
    assert A.sync(gh, p1b, "t2") == "actualizado" and gh.comments == [] and len(gh.issues) == 1  # solo cambia el tiempo: se actualiza en silencio
    p2 = p1b + [dict(id="c", name="C", minutes=None, error=None, runs="0/0")]
    assert A.sync(gh, p2, "t3") == "actualizado" and len(gh.comments) == 1 and "C" in gh.comments[0][1]  # cambia el conjunto: comentario
    assert A.sync(gh, [], "t4") == "cerrado" and gh.issues[0]["state"] == "closed" and "recuperado" in gh.comments[-1][1]
    assert A.sync(gh, [], "t5") == "ok"  # nada que cerrar
    assert A.sync(gh, p1, "t6") == "creado" and len(gh.issues) == 2  # una nueva caida abre un issue nuevo


def test_sin_token_solo_imprime_y_no_falla(tmp_path, monkeypatch, capsys):
    import json
    f = tmp_path / "s.json"
    f.write_text(json.dumps(dict(sources=[src("b", "B", 999)], generated_utc="x")), encoding="utf-8")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert A.main(str(f)) == 0 and "no se toca ningun issue" in capsys.readouterr().out
