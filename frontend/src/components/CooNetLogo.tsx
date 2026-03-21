import { SvgIcon, type SvgIconProps } from "@mui/material";

export default function CooNetLogo(props: SvgIconProps) {
  return (
    <SvgIcon {...props} viewBox="0 0 24 24">
      <path
        d="M18 5.5H8.5C6.843 5.5 5.5 6.843 5.5 8.5v7c0 1.657 1.343 3 3 3H18"
        stroke="currentColor"
        strokeWidth="3"
        strokeLinecap="square"
        strokeLinejoin="miter"
        fill="none"
      />
      <circle cx="18" cy="12" r="2" fill="currentColor" />
    </SvgIcon>
  );
}
