declare module 'react' {
  export type ReactNode = any
  export type FormEvent<T = any> = any
  export function useState<T = any>(initial?: T): [T, (value: T | ((previous: T) => T)) => void]
  export function useEffect(effect: () => void | (() => void), dependencies?: any[]): void
  export function useMemo<T>(factory: () => T, dependencies: any[]): T
  export function useCallback<T extends (...args: any[]) => any>(callback: T, dependencies: any[]): T
  export const StrictMode: any
}

declare module 'react-dom/client' {
  export function createRoot(element: Element | DocumentFragment): { render(node: any): void }
}

declare module 'react/jsx-runtime' {
  export const jsx: any
  export const jsxs: any
  export const Fragment: any
}

declare namespace JSX {
  interface IntrinsicElements { [elementName: string]: any }
}

declare module '*.css' { const value: Record<string, string>; export default value }
