// Generates the Swift (Codable) and Kotlin (kotlinx.serialization) types for
// a place record from the Connecting-app place schema, with quicktype-core.
//
// Usage: node generate.mjs <place.connecting.schema.json> <out.swift> <out.kt>
//
// pipeline/connecting.py runs it. Install with `npm ci --ignore-scripts` here
// first. The quicktype-core version is pinned in package-lock.json, so the
// same schema always gives the same files.

import { readFile, writeFile } from "node:fs/promises";
import { InputData, JSONSchemaInput, JSONSchemaStore, quicktype } from "quicktype-core";

// The schema has no $ref to another file, so nothing is ever fetched.
class NoFetchStore extends JSONSchemaStore {
  async fetch(address) {
    throw new Error(`refusing to fetch ${address}: the schema must be self-contained`);
  }
}

const [schemaPath, swiftPath, kotlinPath] = process.argv.slice(2);
if (!schemaPath || !swiftPath || !kotlinPath) {
  console.error("usage: node generate.mjs <schema> <out.swift> <out.kt>");
  process.exit(2);
}

const schema = JSON.parse(await readFile(schemaPath, "utf8"));

// quicktype's kotlinx output gives a field whose values mix true, false and a
// string (fee, caravans) a sealed class with no serializer that can read them.
// For Kotlin such a field is left untyped, so it decodes as a JsonElement.
function withoutMixedEnums(node) {
  if (Array.isArray(node)) return node.map(withoutMixedEnums);
  if (node === null || typeof node !== "object") return node;
  const kinds = new Set((node.enum ?? []).filter((v) => v !== null).map((v) => typeof v));
  if (kinds.size > 1) {
    const { enum: values, ...rest } = node;
    return { ...rest, description: `${rest.description ?? ""} One of ${JSON.stringify(values)}.`.trim() };
  }
  return Object.fromEntries(Object.entries(node).map(([k, v]) => [k, withoutMixedEnums(v)]));
}

const HEADER =
  "Open Camping DB place record, generated from place.connecting.schema.json by " +
  "tools/types/generate.mjs (https://github.com/opencampingdb/data). Do not edit it.";

async function render(lang, schema, rendererOptions, note) {
  const input = new JSONSchemaInput(new NoFetchStore());
  await input.addSource({ name: "Place", schema: JSON.stringify(schema) });
  const inputData = new InputData();
  inputData.addInput(input);
  const result = await quicktype({
    inputData,
    lang,
    rendererOptions,
    leadingComments: [HEADER, note],
  });
  return result.lines.join("\n") + "\n";
}

await writeFile(
  swiftPath,
  await render("swift", schema, {
    "struct-or-class": "struct",
    "access-level": "public",
    sendable: "true",
    initializers: "false",
  }, "JSONDecoder skips keys a type does not list, so fields added in a later minor format version are ignored."),
);

await writeFile(
  kotlinPath,
  await render("kotlin", withoutMixedEnums(schema), {
    framework: "kotlinx",
    package: "io.github.opencampingdb",
  }, "Decode with Json { ignoreUnknownKeys = true }, so fields added in a later minor format version are ignored."),
);
