import { useI18n } from "../i18n";
import { useEffect, useState } from "react";
import { FileImage, Hash } from "lucide-react";
import { bridge, result, type ImageRead } from "../bridge";
import { HexViewer } from "./HexViewer";
import { BlurFade } from "./motion-ui";

function ImageViewer({
  id,
  name,
  showHex,
}: {
  id: string;
  name: string;
  showHex: () => void;
}) {
  const { t } = useI18n();
  const [image, setImage] = useState<ImageRead | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    setImage(null);
    setError("");
    void result(bridge().read_image(id))
      .then((x) => {
        if (x.mime !== "image/png")
          throw Error(t("Tipo de imagem não suportado."));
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
    <section className="binary-view" aria-label={t("Visualizador de imagem")}>
      <header className="binary-head">
        <span className="binary-head-icon" aria-hidden="true"><FileImage size={15} /></span>
        <strong>{t("Imagem PNG")}</strong>
        <span className="read-only">{t("Somente leitura")}</span>
        <span className="flex-1" />
        <button type="button" className="secondary sm" onClick={showHex}>
          <Hash size={13} aria-hidden="true" /> {t("Ver hex")}
        </button>
      </header>
      {error ? (
        <p role="alert" className="binary-message">
          {error}
        </p>
      ) : image ? (
        <div className="image-stage">
          <BlurFade duration={0.22} yOffset={6} className="image-frame-wrap">
            <div className="image-frame">
              <img
                alt={name}
                src={"data:image/png;base64," + image.base64}
                onError={() =>
                  setError(t("Não foi possível decodificar a imagem PNG."))
                }
              />
            </div>
            <p className="image-meta-pill tabular-nums">
              {image.width} × {image.height} px
            </p>
          </BlurFade>
        </div>
      ) : (
        <p className="binary-message">{t("Carregando…")}</p>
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
