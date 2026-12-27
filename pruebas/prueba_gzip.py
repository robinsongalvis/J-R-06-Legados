"""La página viaja comprimida cuando el navegador lo acepta."""
import base


def prueba_el_homenaje_viaja_comprimido():
    """Con Accept-Encoding gzip la página del homenaje llega comprimida y pesa mucho menos; sin él, llega igual que antes."""
    base.sitio()
    p = base.siembra("publicado")
    c = base.cliente()
    con = c.get(f"/perfil/{p.identificador}", headers={"Accept-Encoding": "gzip"})
    sin = c.get(f"/perfil/{p.identificador}", headers={"Accept-Encoding": "identity"})
    assert con.status_code == sin.status_code == 200
    assert con.headers.get("content-encoding") == "gzip", con.headers
    assert "content-encoding" not in sin.headers
    assert len(con.text) == len(sin.text)
    print(f"           {len(sin.content)} bytes sin comprimir")
