import { QUESTIONS } from "./staff";

export const OPTIONS = ["A", "B", "C", "D"];

/** Reads the grayscale PGM file of a sheet into one brightness (0 black to 255 white) per cell. */
export function cellShades(file: Uint8Array, questions = QUESTIONS): number[][] {
  // Header lines: "P5", "# barcode", "width height", "255". The pixels follow the fourth.
  let start = 0;
  const header: string[] = [];
  while (header.length < 4) {
    const end = file.indexOf(10, start);
    if (end < 0) throw new Error("This file is not an answer sheet.");
    header.push(new TextDecoder().decode(file.subarray(start, end)));
    start = end + 1;
  }
  const [width, height] = header[2].split(" ").map(Number);
  const pixels = file.subarray(start);
  if (header[0] !== "P5" || height % questions !== 0 || width % OPTIONS.length !== 0 || pixels.length !== width * height) {
    throw new Error("This file is damaged and cannot be drawn.");
  }
  const cellWidth = width / OPTIONS.length;
  const cellHeight = height / questions;
  return Array.from({ length: questions }, (_, q) =>
    OPTIONS.map((_option, o) => {
      let total = 0;
      for (let y = q * cellHeight; y < (q + 1) * cellHeight; y++) {
        for (let x = o * cellWidth; x < (o + 1) * cellWidth; x++) total += pixels[y * width + x];
      }
      return Math.round(total / (cellWidth * cellHeight));
    }),
  );
}

export async function loadSheet(session: string, barcode: string): Promise<number[][]> {
  const response = await fetch(`/api/exam/sheets/${encodeURIComponent(barcode)}/image`, {
    headers: { "x-staff-token": session },
  });
  if (response.status === 404) throw new Error("No file has been received for this sheet.");
  if (!response.ok) throw new Error("The sheet image could not be loaded.");
  return cellShades(new Uint8Array(await response.arrayBuffer()));
}
