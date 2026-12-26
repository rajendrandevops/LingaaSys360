/** Presentation aliases only; never changes persisted organization/agent identity. */
export const PRODUCT_NAME = 'LingaaSys∞';
export const PRODUCT_LOGO = '/brand/lingaasys-infinity.png';
export const PRODUCT_TAGLINE = 'CREATING SYSTEMS FOR HUMANITY';
export function displayOrganizationName(name: string) {
  return name === 'LingaaSys360' || !name ? PRODUCT_NAME : name;
}
