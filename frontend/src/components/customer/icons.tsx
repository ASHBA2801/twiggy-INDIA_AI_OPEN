import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement> & { size?: number };

export function IconBase({
  size = 18,
  children,
  ...props
}: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.9}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      {children}
    </svg>
  );
}

export const SearchIcon = (p: IconProps) => (
  <IconBase {...p}>
    <circle cx="11" cy="11" r="7" />
    <path d="m20 20-3.5-3.5" />
  </IconBase>
);

export const MapPinIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M12 21s7-5.4 7-11a7 7 0 1 0-14 0c0 5.6 7 11 7 11Z" />
    <circle cx="12" cy="10" r="2.5" />
  </IconBase>
);

export const StarIcon = (p: IconProps) => (
  <IconBase {...p} fill="currentColor" strokeWidth={1.2}>
    <path d="m12 2.8 2.8 5.7 6.3.9-4.5 4.4 1.1 6.2L12 17l-5.7 3 1.1-6.2-4.5-4.4 6.3-.9Z" />
  </IconBase>
);

export const MaximizeIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M15 3h6v6" />
    <path d="M9 21H3v-6" />
    <path d="M21 3l-7 7" />
    <path d="M3 21l7-7" />
  </IconBase>
);

export const SparkleIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="m12 3 1.9 5.3L19 10l-5.1 1.7L12 17l-1.9-5.3L5 10l5.1-1.7Z" />
    <path d="M19 3v3" />
    <path d="M17.5 4.5h3" />
  </IconBase>
);

export const CartIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M3 5h2l2.2 10.2a2 2 0 0 0 2 1.6h8.4a2 2 0 0 0 1.9-1.5L21 8H6" />
    <circle cx="10" cy="20" r="1.4" />
    <circle cx="18" cy="20" r="1.4" />
  </IconBase>
);

export const UserIcon = (p: IconProps) => (
  <IconBase {...p}>
    <circle cx="12" cy="8" r="4" />
    <path d="M4 20c1.6-3.8 4.8-5.5 8-5.5s6.4 1.7 8 5.5" />
  </IconBase>
);

export const BagIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M6 8h12l1 12H5L6 8Z" />
    <path d="M9 8a3 3 0 0 1 6 0" />
  </IconBase>
);

export const HomeIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M3 11 12 3l9 8" />
    <path d="M5 10v10h14V10" />
  </IconBase>
);

export const HeartIcon = ({ filled, ...p }: IconProps & { filled?: boolean }) => (
  <IconBase {...p} fill={filled ? "currentColor" : "none"}>
    <path d="M12 20.5s-7.5-4.7-9.2-9C1.4 7.9 3.6 4.5 7.2 4.5c2 0 3.6 1 4.8 2.6 1.2-1.6 2.8-2.6 4.8-2.6 3.6 0 5.8 3.4 4.4 7-1.7 4.3-9.2 9-9.2 9Z" />
  </IconBase>
);

export const CloseIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M18 6 6 18" />
    <path d="m6 6 12 12" />
  </IconBase>
);

export const SendIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="m22 2-7 20-4-9-9-4Z" />
    <path d="M22 2 11 13" />
  </IconBase>
);

export const DownloadIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M12 3v12" />
    <path d="m7 10 5 5 5-5" />
    <path d="M4 20h16" />
  </IconBase>
);

export const ArrowLeftIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="m15 18-6-6 6-6" />
  </IconBase>
);

export const ClockIcon = (p: IconProps) => (
  <IconBase {...p}>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 7v5l3 2" />
  </IconBase>
);

export const BikeIcon = (p: IconProps) => (
  <IconBase {...p}>
    <circle cx="6.5" cy="16.5" r="3.5" />
    <circle cx="17.5" cy="16.5" r="3.5" />
    <path d="m10 16.5 3-7h4" />
    <path d="m6.5 16.5 3.5-7H8" />
  </IconBase>
);

export const SettingsIcon = (p: IconProps) => (
  <IconBase {...p}>
    <circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z" />
  </IconBase>
);

export const SupportIcon = (p: IconProps) => (
  <IconBase {...p}>
    <circle cx="12" cy="12" r="9" />
    <circle cx="12" cy="12" r="3.5" />
    <path d="m14.5 9.5 3.8-3.8" />
    <path d="m5.7 18.3 3.8-3.8" />
    <path d="m9.5 9.5-3.8-3.8" />
    <path d="m18.3 18.3-3.8-3.8" />
  </IconBase>
);

export const RotateCcwIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
    <path d="M3 3v5h5" />
  </IconBase>
);

export const ChevronDownIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="m6 9 6 6 6-6" />
  </IconBase>
);

export const CheckIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="m5 12 4.5 4.5L19 7" />
  </IconBase>
);

export const ShieldCheckIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M12 3 4 6.5v5.3c0 4.9 3.4 8.2 8 9.2 4.6-1 8-4.3 8-9.2V6.5L12 3Z" />
    <path d="m9 12 2 2 4-4" />
  </IconBase>
);

export const PlusIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M12 5v14" />
    <path d="M5 12h14" />
  </IconBase>
);

export const FlameIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M12 3s5 4.2 5 9a5 5 0 0 1-10 0c0-2.1 1.1-4.1 2.2-5.4.3 1.4 1.3 2.2 2.2 2.2 0-2.5.6-5.8.6-5.8Z" />
  </IconBase>
);

export const WalletIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M4 7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7Z" />
    <path d="M16 12h4" />
  </IconBase>
);

export const BoltIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M13 2 4.5 13H11l-1 9 9.5-11H13l0-9Z" />
  </IconBase>
);

export const MessageSquareIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M21 14a3 3 0 0 1-3 3H8l-4 4V6a3 3 0 0 1 3-3h11a3 3 0 0 1 3 3v8Z" />
  </IconBase>
);

export const CopyIcon = (p: IconProps) => (
  <IconBase {...p}>
    <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
  </IconBase>
);

export const LinkIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" />
    <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" />
  </IconBase>
);

export const BarChartIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M4 20h16" />
    <path d="M7 20V11" />
    <path d="M12 20V5" />
    <path d="M17 20v-7" />
  </IconBase>
);

export const FileTextIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" />
    <path d="M14 2v6h6" />
    <path d="M8 13h8" />
    <path d="M8 17h6" />
  </IconBase>
);

export const PrinterIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M6 9V3h12v6" />
    <path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2" />
    <rect x="6" y="14" width="12" height="7" rx="1" />
  </IconBase>
);

export const MenuIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M4 7h16" />
    <path d="M4 12h16" />
    <path d="M4 17h16" />
  </IconBase>
);

export const QrCodeIcon = (p: IconProps) => (
  <IconBase {...p}>
    <rect x="3" y="3" width="7" height="7" rx="1" />
    <rect x="14" y="3" width="7" height="7" rx="1" />
    <rect x="3" y="14" width="7" height="7" rx="1" />
    <path d="M14 14h3v3h-3zM20 14v3M14 20h3M20 20h.01" />
  </IconBase>
);

export const CameraIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z" />
    <circle cx="12" cy="13" r="3" />
  </IconBase>
);

export const NavigationIcon = (p: IconProps) => (
  <IconBase {...p}>
    <polygon points="3 11 22 2 13 21 11 13 3 11" />
  </IconBase>
);

export const LocateIcon = (p: IconProps) => (
  <IconBase {...p}>
    <circle cx="12" cy="12" r="7" />
    <circle cx="12" cy="12" r="2.2" fill="currentColor" stroke="none" />
    <path d="M12 2v3M12 19v3M2 12h3M19 12h3" />
  </IconBase>
);

export const VolumeIcon = ({ muted, ...p }: IconProps & { muted?: boolean }) => (
  <IconBase {...p}>
    <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" />
    {muted ? (
      <>
        <path d="m22 9-6 6" />
        <path d="m16 9 6 6" />
      </>
    ) : (
      <>
        <path d="M15.5 8.5a5 5 0 0 1 0 7" />
        <path d="M18.8 5.2a9.5 9.5 0 0 1 0 13.6" />
      </>
    )}
  </IconBase>
);

export const ExternalLinkIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M14 4h6v6" />
    <path d="M10 14 20 4" />
    <path d="M20 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h5" />
  </IconBase>
);

export const ListIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M8 6h13M8 12h13M8 18h13" />
    <circle cx="4" cy="6" r="1" fill="currentColor" stroke="none" />
    <circle cx="4" cy="12" r="1" fill="currentColor" stroke="none" />
    <circle cx="4" cy="18" r="1" fill="currentColor" stroke="none" />
  </IconBase>
);

export const ArrowUpRightIcon = (p: IconProps) => (
  <IconBase {...p}>
    <path d="M7 17 17 7" />
    <path d="M8 7h9v9" />
  </IconBase>
);
