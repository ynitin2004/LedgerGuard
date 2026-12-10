"use client";

import { GenericError } from "@/components/states";
import { Button } from "@/components/ui/button";

/**
 * Every console segment's error.tsx re-exports this. It catches unexpected failures only:
 * known API errors (403, 404, 503) are handled inside the pages with their own message.
 */
export default function RouteError({ retry }: { error: unknown; retry: () => void }) {
  return (
    <GenericError
      message="This page failed to load. Try again; if it keeps failing, reload the browser tab."
      action={
        <Button variant="outline" onClick={() => retry()}>
          Try again
        </Button>
      }
    />
  );
}
