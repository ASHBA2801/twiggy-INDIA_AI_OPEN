"use client";

import { type ChangeEvent, useCallback, useEffect, useRef, useState } from "react";
import jsQR from "jsqr";
import { CameraIcon, CloseIcon, QrCodeIcon } from "@/components/customer/icons";

const QR_CODE_REGEX = /^[A-Z0-9]{6}$/;

interface BarcodeDetectorLike {
  detect: (source: ImageBitmapSource) => Promise<Array<{ rawValue?: string }>>;
}

type BarcodeDetectorCtor = new (options?: { formats?: string[] }) => BarcodeDetectorLike;

function normalizeQrCode(raw: string): string | null {
  const cleaned = raw.trim().toUpperCase();
  if (QR_CODE_REGEX.test(cleaned)) {
    return cleaned;
  }
  return null;
}

export interface PickupQrScannerProps {
  orderId: string;
  onDetected: (code: string) => void;
  onClose: () => void;
}

export function PickupQrScanner({ orderId, onDetected, onClose }: PickupQrScannerProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const rafRef = useRef<number | null>(null);
  const handledRef = useRef(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [cameraState, setCameraState] = useState<"starting" | "active" | "error">("starting");
  const [statusMessage, setStatusMessage] = useState<string>("Starting camera…");
  const [scanError, setScanError] = useState<string | null>(null);
  const [manualCode, setManualCode] = useState<string>("");

  const stopCamera = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
  }, []);

  const handleDecodedValue = useCallback(
    (rawValue: string) => {
      if (handledRef.current) return;
      const code = normalizeQrCode(rawValue);
      if (!code) {
        setScanError(`Scanned QR "${rawValue.slice(0, 24)}" is not a valid 6-character pickup code.`);
        return;
      }
      handledRef.current = true;
      stopCamera();
      onDetected(code);
    },
    [onDetected, stopCamera],
  );

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        stopCamera();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose, stopCamera]);

  useEffect(() => {
    let cancelled = false;

    const startScanning = async () => {
      if (typeof window === "undefined" || !navigator.mediaDevices?.getUserMedia) {
        setCameraState("error");
        setStatusMessage("Live camera is unavailable in this browser. Upload a QR photo or type the 6-character code.");
        return;
      }

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: {
            facingMode: { ideal: "environment" },
            width: { ideal: 1280 },
            height: { ideal: 720 },
          },
          audio: false,
        });

        if (cancelled) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }

        streamRef.current = stream;
        const video = videoRef.current;
        if (video) {
          video.srcObject = stream;
          await video.play();
        }
        setCameraState("active");
        setStatusMessage("Align the parcel pickup QR code inside the frame.");

        const BarcodeDetectorClass = (window as unknown as { BarcodeDetector?: BarcodeDetectorCtor })
          .BarcodeDetector;
        const nativeDetector = BarcodeDetectorClass
          ? (() => {
              try {
                return new BarcodeDetectorClass({ formats: ["qr_code"] });
              } catch {
                return null;
              }
            })()
          : null;

        let lastScanAt = 0;

        const scanFrame = async (timestamp: number) => {
          if (cancelled || handledRef.current) return;
          const v = videoRef.current;
          const canvas = canvasRef.current;

          if (v && canvas && v.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA && timestamp - lastScanAt >= 180) {
            lastScanAt = timestamp;

            if (nativeDetector) {
              try {
                const barcodes = await nativeDetector.detect(v);
                const hit = barcodes.find((b) => typeof b.rawValue === "string" && b.rawValue.trim().length > 0);
                if (hit?.rawValue) {
                  handleDecodedValue(hit.rawValue);
                  return;
                }
              } catch {
                // Fall through to jsQR canvas decode
              }
            }

            const width = v.videoWidth;
            const height = v.videoHeight;
            if (width > 0 && height > 0) {
              canvas.width = width;
              canvas.height = height;
              const ctx = canvas.getContext("2d", { willReadFrequently: true });
              if (ctx) {
                ctx.drawImage(v, 0, 0, width, height);
                const imgData = ctx.getImageData(0, 0, width, height);
                const qr = jsQR(imgData.data, imgData.width, imgData.height, {
                  inversionAttempts: "attemptBoth",
                });
                if (qr?.data) {
                  handleDecodedValue(qr.data);
                  return;
                }
              }
            }
          }

          if (!cancelled && !handledRef.current) {
            rafRef.current = requestAnimationFrame((ts) => {
              void scanFrame(ts);
            });
          }
        };

        rafRef.current = requestAnimationFrame((ts) => {
          void scanFrame(ts);
        });
      } catch (err) {
        if (cancelled) return;
        const message =
          err instanceof DOMException && err.name === "NotAllowedError"
            ? "Camera permission denied. Allow camera access or upload a QR photo below."
            : err instanceof DOMException && err.name === "NotFoundError"
              ? "No camera detected on this device. Upload a QR photo or type the 6-character code."
              : "Could not start the camera. You can upload a QR photo or type the 6-character code below.";
        setCameraState("error");
        setStatusMessage(message);
      }
    };

    void startScanning();

    return () => {
      cancelled = true;
      stopCamera();
    };
  }, [handleDecodedValue, stopCamera]);

  const handleFileUpload = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;

    setScanError(null);
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        const canvas = canvasRef.current ?? document.createElement("canvas");
        canvas.width = img.naturalWidth || img.width;
        canvas.height = img.naturalHeight || img.height;
        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        if (!ctx) {
          setScanError("Could not read image data.");
          return;
        }
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
        const qr = jsQR(imgData.data, imgData.width, imgData.height, {
          inversionAttempts: "attemptBoth",
        });
        if (!qr?.data) {
          setScanError("No QR code found in that image. Try a clearer photo or type the 6-character code.");
          return;
        }
        handleDecodedValue(qr.data);
      };
      img.onerror = () => {
        setScanError("Could not open that image file.");
      };
      img.src = String(reader.result ?? "");
    };
    reader.readAsDataURL(file);
  };

  const handleManualSubmit = () => {
    const code = normalizeQrCode(manualCode);
    if (!code) {
      setScanError("Enter a valid 6-character alphanumeric pickup code.");
      return;
    }
    handledRef.current = true;
    stopCamera();
    onDetected(code);
  };

  return (
    <div
      className="qr-scanner-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="qr-scanner-title"
      data-testid="pickup-qr-scanner-modal"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          stopCamera();
          onClose();
        }
      }}
    >
      <div className="qr-scanner-dialog">
        <div className="qr-scanner-header">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <QrCodeIcon width={20} height={20} />
            <div>
              <h2 id="qr-scanner-title" style={{ margin: 0, fontSize: 17 }}>
                Scan Pickup QR
              </h2>
              <p className="muted-copy" style={{ margin: 0, fontSize: 12.5 }}>
                Order <strong>{orderId}</strong>
              </p>
            </div>
          </div>
          <button
            type="button"
            className="btn-ghost"
            aria-label="Close QR scanner"
            onClick={() => {
              stopCamera();
              onClose();
            }}
          >
            <CloseIcon width={18} height={18} />
          </button>
        </div>

        <div className="qr-scanner-viewport">
          <video
            ref={videoRef}
            playsInline
            muted
            autoPlay
            className={`qr-scanner-video${cameraState === "active" ? " visible" : ""}`}
          />
          {cameraState === "active" && (
            <div className="qr-scanner-reticle" aria-hidden="true">
              <span className="qr-scanner-corner tl" />
              <span className="qr-scanner-corner tr" />
              <span className="qr-scanner-corner bl" />
              <span className="qr-scanner-corner br" />
              <span className="qr-scanner-beam" />
            </div>
          )}
          {cameraState !== "active" && (
            <div className="qr-scanner-placeholder">
              <CameraIcon width={32} height={32} />
              <p style={{ margin: 0, fontSize: 13.5, lineHeight: 1.45 }}>{statusMessage}</p>
            </div>
          )}
        </div>

        <canvas ref={canvasRef} style={{ display: "none" }} aria-hidden="true" />

        {scanError && (
          <div className="error-banner" role="alert" style={{ margin: 0, fontSize: 13 }}>
            {scanError}
          </div>
        )}

        <div className="qr-scanner-actions">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            capture="environment"
            style={{ display: "none" }}
            data-testid="qr-scanner-file-input"
            onChange={handleFileUpload}
          />
          <button
            type="button"
            className="btn-secondary"
            style={{ flex: 1, justifyContent: "center" }}
            onClick={() => fileInputRef.current?.click()}
          >
            <CameraIcon width={16} height={16} />
            <span>Upload / Capture QR Photo</span>
          </button>
        </div>

        <div className="qr-scanner-manual">
          <label htmlFor="qr-scanner-manual-input" className="muted-copy" style={{ fontSize: 12.5 }}>
            Or type the 6-character code manually
          </label>
          <div style={{ display: "flex", gap: 8 }}>
            <input
              id="qr-scanner-manual-input"
              type="text"
              className="field-input num"
              maxLength={6}
              placeholder="e.g. A7K9P2"
              value={manualCode}
              onChange={(e) => {
                setManualCode(e.target.value.toUpperCase());
                setScanError(null);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  handleManualSubmit();
                }
              }}
            />
            <button
              type="button"
              className="btn-primary"
              data-testid="qr-scanner-manual-submit"
              onClick={handleManualSubmit}
            >
              Verify
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
