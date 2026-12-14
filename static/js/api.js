// Every call to the FastAPI backend goes through api().

export async function api(method, path, body) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => d.msg).join("; ")  // FastAPI validation errors
      : data.detail;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return data;
}
