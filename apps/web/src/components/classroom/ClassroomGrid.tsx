"use client";

import type { ReactNode } from "react";
import { StudentAvatar } from "@/components/classroom/StudentAvatar";

interface ClassroomGridProps {
  children: ReactNode;
}

function ClassroomGridRoot({ children }: ClassroomGridProps) {
  return <div className="flex flex-col gap-space-3">{children}</div>;
}

export const ClassroomGrid = Object.assign(ClassroomGridRoot, {
  Avatar: StudentAvatar,
});
