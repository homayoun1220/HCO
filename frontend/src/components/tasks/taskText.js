// Prompt text for plugin families. The server sends a prompt key and params;
// params that name a shape or colour are translated too.
export function promptText(t, challengeData) {
  const key = challengeData?.prompt_key
  if (!key) return ''
  const params = { ...(challengeData.prompt_params ?? {}) }
  if (params.shape) params.shape = t(`tasks.shapesPlural.${params.shape}`)
  if (params.color) params.color = t(`tasks.colors.${params.color}`)
  return t(`tasks.prompts.${key}`, params)
}
