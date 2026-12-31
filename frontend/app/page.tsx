"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { isLocalUser, loadCurrentUser } from "./reader-api";

export default function HomePage() {
  const router = useRouter();
  useEffect(() => {
    // Explaining your own papers works on your own computer. A shared server opens the library.
    void loadCurrentUser().then((user) => router.replace(isLocalUser(user) ? "/explain" : "/library")).catch(() => router.replace("/library"));
  }, [router]);
  return <main className="reader-loading"><div className="eyebrow">PAPERLENS</div><h1>Opening PaperLens…</h1></main>;
}
