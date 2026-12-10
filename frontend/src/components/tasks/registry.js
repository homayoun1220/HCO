import Reasoning from '../Reasoning'
import Perceptual from '../Perceptual'
import ChoiceTask from './ChoiceTask'
import SearchTask from './SearchTask'
import MotTask from './MotTask'
import SequenceTask from './SequenceTask'
import ReactionTask from './ReactionTask'

// Frontend side of the challenge plugins: which component renders a family,
// and what to submit when the per-item timer runs out.
const BY_INTERACTION = {
  choice: { component: ChoiceTask, timeoutAnswer: { choice: -1 } },
  text: { component: Reasoning, timeoutAnswer: { answer: '' } },
  tap: { component: SearchTask, timeoutAnswer: { taps: [] } },
  mot: { component: MotTask, timeoutAnswer: { taps: [] } },
  sequence: { component: SequenceTask, timeoutAnswer: { taps: [] } },
  reaction: { component: ReactionTask, timeoutAnswer: { taps: [] } },
}

const BY_FAMILY = {
  perceptual: { component: Perceptual, timeoutAnswer: { selected_index: -1 } },
  reasoning: BY_INTERACTION.text,
}

export function taskFor(family, interaction) {
  return BY_FAMILY[family] ?? BY_INTERACTION[interaction] ?? null
}

export function isPluginDataReady(data) {
  return Boolean(data && typeof data === 'object' && data.family)
}
