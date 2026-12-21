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
