interface ExternalLinkButtonProps {
  href: string;
  label: string;
}

export default function ExternalLinkButton({ href, label }: ExternalLinkButtonProps) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="control-outline inline-flex min-h-[44px] items-center break-all px-4 font-semibold no-underline"
      title={href}
    >
      {label} <span aria-hidden="true">↗</span>
    </a>
  );
}
