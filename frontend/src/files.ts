/** A chosen file and the name to show for it, with its folder if it came from one. */
export type Chosen = { file: File; name: string };

export function fromInput(files: FileList): Chosen[] {
  return Array.from(files, (file) => ({ file, name: file.webkitRelativePath || file.name }));
}

/** All dropped files, including those in subfolders. */
export async function fromDrop(data: DataTransfer): Promise<Chosen[]> {
  // The browser empties `data` as soon as this function first waits, so read all entries now.
  const entries = Array.from(data.items, (item) => item.webkitGetAsEntry()).filter((entry) => entry !== null);
  return (await Promise.all(entries.map(filesIn))).flat();
}

async function filesIn(entry: FileSystemEntry): Promise<Chosen[]> {
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject));
    return [{ file, name: entry.fullPath.replace(/^\//, "") }];
  }
  const reader = (entry as FileSystemDirectoryEntry).createReader();
  const found: Chosen[] = [];
  // Chrome hands out a folder in portions of 100 and ends with an empty one.
  for (;;) {
    const portion = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
    if (!portion.length) return found;
    found.push(...(await Promise.all(portion.map(filesIn))).flat());
  }
}
