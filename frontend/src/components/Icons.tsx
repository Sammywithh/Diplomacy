import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement>;

function baseProps(props: IconProps): IconProps {
  return {
    width: 16,
    height: 16,
    viewBox: "0 0 16 16",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.5,
    strokeLinecap: "square",
    strokeLinejoin: "miter",
    "aria-hidden": true,
    ...props,
  };
}

export function IconHold(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <circle cx="8" cy="8" r="5" />
      <circle cx="8" cy="8" r="1.5" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function IconMove(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M2.5 8h10" />
      <path d="M9 4.5L12.5 8 9 11.5" />
    </svg>
  );
}

export function IconSupport(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M8 2.5L13 4.8v3.6c0 2.6-2.1 4.4-5 5.1-2.9-.7-5-2.5-5-5.1V4.8L8 2.5z" />
      <path d="M8 6v4M6 8h4" />
    </svg>
  );
}

export function IconConvoy(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M2 10.5c1.5 1 3 1 4.5 0s3-1 4.5 0 2 1 3 0" />
      <path d="M3.5 8h9l-1-3h-7l-1 3z" />
      <path d="M8 5V2.5" />
    </svg>
  );
}

export function IconRetreat(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M13 8H4" />
      <path d="M7 4.5L3.5 8 7 11.5" />
      <path d="M13 4v8" />
    </svg>
  );
}

export function IconDisband(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M4 4l8 8" />
      <path d="M12 4l-8 8" />
    </svg>
  );
}

export function IconBuild(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M8 3v10" />
      <path d="M3 8h10" />
    </svg>
  );
}

export function IconWaive(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M3 8h10" />
    </svg>
  );
}

export function IconPlus(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M8 3.5v9M3.5 8h9" />
    </svg>
  );
}

export function IconMinus(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M3.5 8h9" />
    </svg>
  );
}

export function IconReset(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M3 8a5 5 0 1 1 1.5 3.6" />
      <path d="M3 4.5V8h3.5" />
    </svg>
  );
}

export function IconCopy(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <rect x="5.5" y="5.5" width="7.5" height="7.5" />
      <path d="M3 10.5V3h7.5" />
    </svg>
  );
}

export function IconCheck(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M3 8.5l3.2 3.2L13 4.5" />
    </svg>
  );
}

export function IconClose(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M4 4l8 8M12 4l-8 8" />
    </svg>
  );
}

export function IconChevronLeft(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M10 3.5L5.5 8 10 12.5" />
    </svg>
  );
}

export function IconChevronRight(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M6 3.5L10.5 8 6 12.5" />
    </svg>
  );
}

export function IconTrash(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M3 4.5h10" />
      <path d="M6 4.5V3h4v1.5" />
      <path d="M4.5 4.5l.7 8.5h5.6l.7-8.5" />
    </svg>
  );
}

export function IconEdit(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M9.5 3.5l3 3-7 7H2.5v-3l7-7z" />
    </svg>
  );
}

export function IconAlert(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M8 2.5L14 13H2L8 2.5z" />
      <path d="M8 6.5v3" />
      <circle cx="8" cy="11.2" r="0.6" fill="currentColor" stroke="none" />
    </svg>
  );
}

export function IconRefresh(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M13 8a5 5 0 1 1-1.3-3.4" />
      <path d="M13 3v3h-3" />
    </svg>
  );
}

export function IconLogout(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M6 3H3v10h3" />
      <path d="M7 8h6" />
      <path d="M10.5 5.5L13 8l-2.5 2.5" />
    </svg>
  );
}

export function IconHistory(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <circle cx="8" cy="8" r="5.5" />
      <path d="M8 5v3.2l2.3 1.3" />
    </svg>
  );
}

export function IconLink(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M6.8 9.2l2.4-2.4" />
      <path d="M5.5 6.5L4.1 7.9a2.5 2.5 0 0 0 3.5 3.5L9 10" />
      <path d="M10.5 9.5l1.4-1.4a2.5 2.5 0 0 0-3.5-3.5L7 6" />
    </svg>
  );
}

export function IconChevronDown(props: IconProps) {
  return (
    <svg {...baseProps(props)}>
      <path d="M4 6l4 4 4-4" />
    </svg>
  );
}
