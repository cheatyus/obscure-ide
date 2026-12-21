import { useCallback, useEffect, useRef, type PointerEvent as ReactPointerEvent } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { useI18n } from "../i18n";
import {
  ArrowUpRight,
  FolderOpen,
  Folder,
  FilePlus2,
  FileCode2,
  Command,
  Keyboard,
  History,
} from "lucide-react";
import type { RecentWorkspace } from "../bridge";
import { SpotlightBorderSurface } from "./motion-ui";
import "./welcome-spatial.css";

gsap.registerPlugin(useGSAP);

function useTiltController() {
  const raf = useRef(0);
  const onPointerMove = useCallback((event: ReactPointerEvent<HTMLElement>) => {
    if (event.pointerType === "touch") return;
    const el = event.currentTarget;
    const clientX = event.clientX;
    const clientY = event.clientY;
    if (raf.current) cancelAnimationFrame(raf.current);
    raf.current = requestAnimationFrame(() => {
      raf.current = 0;
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const px = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
      const py = Math.max(0, Math.min(1, (clientY - rect.top) / rect.height));
      el.style.setProperty("--tilt-x", `${((0.5 - py) * 5.5).toFixed(2)}deg`);
      el.style.setProperty("--tilt-y", `${((px - 0.5) * 7.5).toFixed(2)}deg`);
    });
  }, []);

  const onPointerLeave = useCallback((event: ReactPointerEvent<HTMLElement>) => {
    if (raf.current) {
      cancelAnimationFrame(raf.current);
      raf.current = 0;
    }
    const el = event.currentTarget;
    el.style.setProperty("--tilt-x", "0deg");
    el.style.setProperty("--tilt-y", "0deg");
  }, []);

  useEffect(() => () => {
    if (raf.current) cancelAnimationFrame(raf.current);
  }, []);

  return { onPointerMove, onPointerLeave };
}

export function Welcome({
  folder,
  file,
  newFile,
  commands,
  recents = [],
  openRecent,
  showRecent,
}: {
  folder: () => void;
  file: () => void;
  newFile: () => void;
  commands: () => void;
  recents?: readonly RecentWorkspace[];
  openRecent?: (id: string) => void;
  showRecent?: () => void;
}) {
  const { t: tr } = useI18n();
  const rootRef = useRef<HTMLElement>(null);
  const tiltMain = useTiltController();
  const tiltFile = useTiltController();
  const visibleRecents = recents.slice(0, 4);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add("(prefers-reduced-motion: no-preference)", () => {
        const tl = gsap.timeline({ defaults: { ease: "power3.out", duration: 0.38 } });
        tl.from(".welcome-brand", { autoAlpha: 0, y: 8, clearProps: "transform,opacity" })
          .from(".welcome-hero-col h1, .welcome-hero-col > p", { autoAlpha: 0, y: 10, stagger: 0.05, clearProps: "transform,opacity" }, "<0.04")
          .from(".welcome .launch-tilt-wrap", { autoAlpha: 0, y: 12, stagger: 0.05, clearProps: "transform,opacity" }, "<0.05")
          .from(".welcome .welcome-bento-card, .welcome .welcome-recent-row, .welcome .shortcut", { autoAlpha: 0, y: 8, stagger: 0.028, clearProps: "transform,opacity" }, "<0.05");
      });
      return () => mm.revert();
    },
    { scope: rootRef },
  );

  return (
    <section
      ref={rootRef}
      className="welcome"
      data-testid="welcome"
    >
      <div className="welcome-grid-overlay" aria-hidden="true" />
      <div className="welcome-scroll">
        <div className="welcome-stage-grid">
          <div className="welcome-content welcome-hero-col">
            <div className="welcome-brand">
              <i />
              {tr("PROJETOS E ARQUIVOS")}
            </div>
            <h1>
              {tr("Espaço de trabalho")}<span>.</span>
            </h1>
            <p>{tr("Abra um projeto para começar a editar.")}</p>

            <div className="launchers">
              <div
                className="launch-tilt-wrap"
                onPointerMove={tiltMain.onPointerMove}
                onPointerLeave={tiltMain.onPointerLeave}
              >
                <SpotlightBorderSurface asButton className="launch main-launch" onClick={folder}>
                  <span className="launch-icon-well" aria-hidden="true">
                    <FolderOpen size={19} />
                  </span>
                  <span className="launch-copy">
                    <strong>{tr("Abrir pasta")}</strong>
                    <small>{tr("Explorar um projeto")}</small>
                  </span>
                  <ArrowUpRight size={14} className="launch-arrow" aria-hidden="true" />
                </SpotlightBorderSurface>
              </div>
              <div
                className="launch-tilt-wrap"
                onPointerMove={tiltFile.onPointerMove}
                onPointerLeave={tiltFile.onPointerLeave}
              >
                <SpotlightBorderSurface asButton className="launch" onClick={file}>
                  <span className="launch-icon-well" aria-hidden="true">
                    <FileCode2 size={19} />
                  </span>
                  <span className="launch-copy">
                    <strong>{tr("Abrir arquivo")}</strong>
                    <small>{tr("Editar um documento")}</small>
                  </span>
                  <ArrowUpRight size={14} className="launch-arrow" aria-hidden="true" />
                </SpotlightBorderSurface>
              </div>
            </div>
          </div>

          <div className="welcome-bento-col">
            <div className="welcome-bento-card welcome-recents">
              <div className="shortcut-title">
                <History size={13} aria-hidden="true" />
                <span>{tr("RECENTES")}</span>
                {recents.length > 0 && (
                  <span className="welcome-bento-count">{recents.length}</span>
                )}
                <i />
                {recents.length > 4 && showRecent && (
                  <button type="button" className="welcome-recents-more" onClick={showRecent}>
                    {tr("Abrir recente…")}
                  </button>
                )}
              </div>
              {visibleRecents.length > 0 && openRecent ? (
                <div className="welcome-recents-list">
                  {visibleRecents.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className="welcome-recent-row"
                      onClick={() => openRecent(item.id)}
                      title={item.name}
                    >
                      <Folder size={13} aria-hidden="true" />
                      <strong className="welcome-recent-name"><bdi>{item.name}</bdi></strong>
                      <span className="welcome-recent-path">{item.kind === "workspace" ? tr("Espaço") : tr("Pasta")}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="welcome-recent-empty">
                  <span>{tr("Nenhuma pasta ou workspace recente.")}</span>
                </div>
              )}
            </div>

            <div className="welcome-bento-card welcome-shortcuts-card">
              <div className="shortcut-title">
                <Keyboard size={14} aria-hidden="true" />
                <span>{tr("ACESSO RÁPIDO")}</span>
                <i />
              </div>
              <div className="welcome-shortcuts-list">
                <button type="button" className="shortcut" onClick={newFile}>
                  <FilePlus2 size={15} aria-hidden="true" />
                  {tr("Novo arquivo")}
                  <span>
                    <kbd>Ctrl</kbd>
                    <kbd>N</kbd>
                  </span>
                </button>
                <button type="button" className="shortcut" onClick={commands}>
                  <Command size={15} aria-hidden="true" />
                  {tr("Paleta de comandos")}
                  <span>
                    <kbd>Ctrl</kbd>
                    <kbd>Shift</kbd>
                    <kbd>P</kbd>
                  </span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
