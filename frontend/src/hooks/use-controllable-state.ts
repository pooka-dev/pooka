"use client";

import { useCallback, useRef, useState } from "react";

/** Value that is controlled when `prop` is defined and internal otherwise. */
export function useControllableState<T>({
  prop,
  defaultProp,
  onChange,
}: {
  prop?: T;
  defaultProp: T;
  onChange?: (value: T) => void;
}): [T, (value: T) => void] {
  const [internal, setInternal] = useState(defaultProp);
  const controlled = prop !== undefined;
  const value = controlled ? prop : internal;
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  const setValue = useCallback(
    (next: T) => {
      if (!controlled) setInternal(next);
      if (next !== value) onChangeRef.current?.(next);
    },
    [controlled, value],
  );

  return [value, setValue];
}
