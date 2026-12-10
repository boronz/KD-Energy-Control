/* Kleine typed client voor de HEMS-API.
 *
 * De types staan in JSDoc; de runtime gebruikt gewone fetch. Zo blijft de
 * frontend dependency-vrij, maar zijn responses wel expliciet beschreven.
 */

/**
 * @typedef {Object} V1Diagnostics
 * @property {string} version
 * @property {number} uptime_s
 * @property {string} mode
 * @property {boolean} safe_mode
 * @property {boolean} database
 * @property {Object<string, string>} adapters
 * @property {string[]} warnings
 * @property {Object<string, any>} data_health
 * @property {Object<string, any>} control_plane
 */

/**
 * @typedef {Object} V1ControlPlane
 * @property {boolean} feature_enabled
 * @property {Object<string, any>} authorities
 * @property {Array<Object<string, any>>} history
 * @property {Array<Object<string, any>>} incidents
 * @property {number} observed
 */

/**
 * @typedef {Object} V1Audit
 * @property {Array<Object<string, any>>} events
 */

/** @typedef {{ [key: string]: string }} AdapterHealth */

const HEMSApiV1 = {
  base: "api",

  /**
   * @param {string} path
   * @returns {Promise<any>}
   */
  async get(path) {
    const response = await fetch(`${this.base}/${path}`, { credentials: "same-origin" });
    if (response.status === 401) {
      const error = new Error("Authenticatie vereist");
      error.status = 401;
      throw error;
    }
    const text = await response.text();
    const data = text ? JSON.parse(text) : null;
    if (!response.ok) {
      throw new Error((data && data.detail) || response.statusText || `HTTP ${response.status}`);
    }
    return data;
  },

  /** @returns {Promise<V1Diagnostics>} */
  async diagnostics() { return this.get("system/diagnostics"); },

  /** @returns {Promise<V1ControlPlane>} */
  async controlPlane() { return this.get("control-plane"); },

  /** @param {number} [limit] @returns {Promise<V1Audit>} */
  async audit(limit = 10) { return this.get(`control-plane/audit?limit=${limit}`); },
};

window.HEMSApiV1 = HEMSApiV1;
