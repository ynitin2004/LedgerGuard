"use client";

import { GenericError } from "@/components/states";
import { Button } from "@/components/ui/button";

/** Unexpected failures in /rules. Known API errors are handled in the pages. */
export default function RulesError({ retry }: { error: unknown; retry: () => void }) {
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
