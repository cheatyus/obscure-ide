import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, FileImage, Hash } from "lucide-react";
import { bridge, result, type HexPage, type ImageRead } from "../bridge";

const PAGE_SIZE = 4096;
function offsetLabel(n: number) {
  return "0x" + n.toString(16).toUpperCase().padStart(8, "0");
}
function hexRows(hex: string) {
  const rows = [];
  for (let i = 0; i < hex.length; i += 32) {
    const group = [],
      chunk = hex.slice(i, i + 32);
    let ascii = "";
    for (let j = 0; j < chunk.length; j += 2) {
      const x = chunk.slice(j, j + 2),
        n = parseInt(x, 16);
      group.push(x.toUpperCase());
      ascii += n >= 32 && n <= 126 ? String.fromCharCode(n) : "·";
    }
    rows.push({ group, ascii });
  }
  return rows;
}
export function PreviewViewer({
  id,
  name,
  mode,
  showHex,
}: {
  id: string;
  name: string;
  mode: "hex" | "image";
  showHex: () => void;
}) {
  const [offset, setOffset] = useState(0),
    [binary, setBinary] = useState<HexPage | null>(null),
    [image, setImage] = useState<ImageRead | null>(null),
    [error, setError] = useState(""),
    [pending, setPending] = useState(true);
  useEffect(() => {
    let alive = true;
    setError("");
    setPending(true);
    const task =
      mode === "hex"
        ? result(bridge().read_hex(id, offset)).then((x) => {
            if (alive) setBinary(x);
          })
        : result(bridge().read_image(id)).then((x) => {
            if (x.mime !== "image/png")
              throw Error("Tipo de imagem não suportado.");
            if (alive) setImage(x);
          });
    task
      .catch((e) => {
        if (alive) setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (alive) setPending(false);
      });
    return () => {
      alive = false;
    };
  }, [id, mode, offset]);
  const page = binary?.offset === offset ? binary : null;
  return (
    <section
      className="binary-view"
      aria-label={
        mode === "hex" ? "Visualizador hexadecimal" : "Visualizador de imagem"
      }
    >
      <header className="binary-head">
        {mode === "hex" ? <Hash size={15} /> : <FileImage size={15} />}{" "}
        <strong>{mode === "hex" ? "Hexadecimal" : "Imagem PNG"}</strong>
        <span className="read-only">Somente leitura</span>
        <span className="flex-1" />
        {mode === "image" ? (
          <button className="secondary sm" onClick={showHex}>
            <Hash size={13} />
            Ver hex
          </button>
        ) : (
          <div className="hex-pagination" aria-label="Paginação hexadecimal">
            {page && page.size > 0 && (
              <small>
                {offsetLabel(page.offset)} · {page.size.toLocaleString("pt-BR")}{" "}
                bytes
              </small>
            )}
            <button
              aria-label="Página anterior de bytes"
              title="Página anterior de bytes"
              disabled={pending || offset === 0}
              onClick={() => setOffset((p) => Math.max(0, p - PAGE_SIZE))}
            >
              <ChevronLeft size={16} />
            </button>
            <button
              aria-label="Próxima página de bytes"
              title="Próxima página de bytes"
              disabled={pending || page?.next_offset == null}
              onClick={() => setOffset(page?.next_offset || 0)}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        )}
      </header>
      {pending ? (
        <p className="binary-message">Carregando…</p>
      ) : error ? (
        <p role="alert" className="binary-message">
          {error}
        </p>
      ) : mode === "image" && image ? (
        <div className="image-stage">
          <img
            alt={name}
            src={"data:image/png;base64," + image.base64}
            onError={() =>
              setError("Não foi possível decodificar a imagem PNG.")
            }
          />
          <p>
            {image.width} × {image.height}px
          </p>
        </div>
      ) : page ? (
        page.size ? (
          <div className="hex-scroll">
            <table className="hex-grid">
              <thead>
                <tr>
                  <th>Offset</th>
                  {Array.from({ length: 16 }, (_, i) => (
                    <th key={i}>
                      {i.toString(16).toUpperCase().padStart(2, "0")}
                    </th>
                  ))}
                  <th>ASCII</th>
                </tr>
              </thead>
              <tbody>
                {hexRows(page.hex).map((row, i) => (
                  <tr key={i}>
                    <th>{offsetLabel(page.offset + i * 16)}</th>
                    {Array.from({ length: 16 }, (_, j) => (
                      <td key={j}>{row.group[j] || ""}</td>
                    ))}
                    <td className="hex-ascii">{row.ascii}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="binary-message">Arquivo vazio.</p>
        )
      ) : null}
    </section>
  );
}
