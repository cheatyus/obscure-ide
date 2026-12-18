import { useEffect, useState } from "react";
import { FileImage, Hash } from "lucide-react";
import { bridge, result, type ImageRead } from "../bridge";
import { HexViewer } from "./HexViewer";

function ImageViewer({
  id,
  name,
  showHex,
}: {
  id: string;
  name: string;
  showHex: () => void;
}) {
  const [image, setImage] = useState<ImageRead | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    setImage(null);
    setError("");
    void result(bridge().read_image(id))
      .then((x) => {
        if (x.mime !== "image/png")
          throw Error("Tipo de imagem não suportado.");
        if (alive) setImage(x);
      })
      .catch((e) => {
        if (alive) setError(e instanceof Error ? e.message : String(e));
      });
    return () => {
      alive = false;
    };
  }, [id]);
  return (
    <section className="binary-view" aria-label="Visualizador de imagem">
      <header className="binary-head">
        <FileImage size={15} /> <strong>Imagem PNG</strong>
        <span className="read-only">Somente leitura</span>
        <span className="flex-1" />
        <button className="secondary sm" onClick={showHex}>
          <Hash size={13} /> Ver hex
        </button>
      </header>
      {error ? (
        <p role="alert" className="binary-message">
          {error}
        </p>
      ) : image ? (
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
      ) : (
        <p className="binary-message">Carregando…</p>
      )}
    </section>
  );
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
  return mode === "hex" ? (
    <HexViewer key={id} id={id} name={name} />
  ) : (
    <ImageViewer key={id} id={id} name={name} showHex={showHex} />
  );
}
