export function CarDrLogo({ size = "md" }) {
  const h = size === "lg" ? "h-12" : "h-9";
  return (
    <img
      src="/cardr_logo.png"
      alt="CarDr"
      data-testid="cardr-logo"
      className={`${h} w-auto select-none`}
      draggable={false}
    />
  );
}
