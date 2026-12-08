import { Banner } from "@astryxdesign/core/Banner";

export function FormError({ message }: { message?: string | null }) {
  if (!message) return null;
  return (
    <div role="alert">
      <Banner status="error" title={message} />
    </div>
  );
}

export function FormSuccess({ message }: { message?: string | null }) {
  if (!message) return null;
  return (
    <div role="status">
      <Banner status="success" title={message} />
    </div>
  );
}
