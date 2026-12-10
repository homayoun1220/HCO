import { describe, expect, it } from 'vitest'
import { translate } from '../../i18n/LanguageContext'
import { promptText } from './taskText'

const tEn = (key, vars) => translate('en', key, vars)
const tEs = (key, vars) => translate('es', key, vars)

describe('promptText', () => {
  it('translates prompt and shape parameter', () => {
    const data = { prompt_key: 'shape_count', prompt_params: { shape: 'square' } }
    expect(promptText(tEn, data)).toBe('How many squares are there? (any orientation)')
    expect(promptText(tEs, data)).toContain('cuadrados')
  })

  it('returns an empty string without a prompt', () => {
    expect(promptText(tEn, {})).toBe('')
  })

  it('has every prompt in both languages', () => {
    for (const key of ['shape_count', 'mental_rotation', 'odd_one_out', 'brief_exposure', 'stroop_ink', 'stroop_word',
      'visual_search', 'mot', 'sequence_memory', 'reaction']) {
      for (const t of [tEn, tEs]) {
        expect(t(`tasks.prompts.${key}`)).not.toBe(`tasks.prompts.${key}`)
      }
    }
  })
})
