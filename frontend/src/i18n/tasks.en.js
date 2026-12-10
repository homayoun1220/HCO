// Strings for plugin challenge families (self-test and lab).
export default {
  hidden: 'Hidden',
  prompts: {
    shape_count: 'How many {{shape}} are there? (any orientation)',
    mental_rotation: 'Is the right shape the left one rotated, or its mirror image?',
    odd_one_out: 'One shape is different from all the others. Which one?',
    brief_exposure: 'How many {{shape}} did you see?',
  },
  labels: {
    same: 'Same (rotated)',
    mirrored: 'Mirrored',
  },
  shapesPlural: {
    circle: 'circles',
    triangle: 'triangles',
    square: 'squares',
    star: 'stars',
  },
  colors: {},
  families: {
    reasoning: 'Number sequences',
    perceptual: 'Shape matching',
    shape_count: 'Count the shapes',
    mental_rotation: 'Mental rotation',
    odd_one_out: 'Odd one out',
    brief_exposure: 'Flash count',
  },
  intro: {
    reasoning: 'Type the next number in the sequence.',
    shape_count: 'Count one kind of shape among overlapping, rotated ones.',
    mental_rotation: 'Rotated copy or mirror image?',
    odd_one_out: 'Tap the shape that differs.',
    brief_exposure: 'Shapes flash briefly — remember what you saw.',
  },
}
