import { api } from "./api.js";

export function listUsers({ search = "", limit = 50, offset = 0 } = {}) {
  const params = new URLSearchParams({ limit, offset });
  if (search) params.set("search", search);
  return api(`/admin/users?${params}`);
}

export function changeUserRole(userId, role) {
  return api(`/admin/users/${userId}/role`, {
    method: "PATCH",
    body: JSON.stringify({ role }), // "user" ou "admin"
  });
}

export function blockUser(userId) {
  return api(`/admin/users/${userId}/block`, { method: "POST" });
}

export function unblockUser(userId) {
  return api(`/admin/users/${userId}/unblock`, { method: "POST" });
}
