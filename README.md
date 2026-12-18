# BirdEvoSim
Benjamin Sullivan Flex Friday project 2026-2027

This project simulates a population of creatures (called Birds in the code) that evolve to create their own language by making red, green, and blue sounds. The goal is that by introducing a scenario where it is mutually beneficial to communicate with one another, the birds will create their own language.

## 12/18/26
Tried lots of changes to get birds to locate the point
- Removed hidden layer
- Temporarily removed biases
- Switched from sigmoid to tanh
- Tournament based selection criteria
- Switched movements to be probibalistic, rather than deterministic
- Switched vision to display direction, not distance xy
Planning to add a new trial with walls, and add bird vision

## 12/11/26
Out sick

## 12/4/26
Small optimizations and attempted new task
- Birds spawn in a random spot
- Goal spawns in a random spot
- The bird's position and goal position are fed to birds each tick
- Birds are rewarded for making it close to goal
Tried archaiac things to get them to evolve (in vain)
Will get this one working over the next week

## 11/20/26
Today I added a replay storing and playing system
Storing
- Replays are stored as a folder of ".bird" files
- Replays are numbered by the episode/moon phase
- Replay folders can be loaded by replaym.py
Playing
- Fully GPT generated (my project is an evolution project, not a visualiser project)
- Can play through replay folders
- Fun extra controls
- Will tighten up bugs later

## 10/30/26
I've added two things

Mutations
- Surviving creatures make copies of themselves with slight mutations to brain wiring
- Mutated creatures are scattered into the next generation
Moons
- As a simple first criteria, this simulation is a 64x64 grid with two possible scenarios
    - Moon 0
    - Moon 1
- Creatures observe the moon
- If Moon 0
    - Creatures must end day in 8 leftmost tiles to survive
- If Moon 1
    - Creatures must end day in 8 rightmost tiles to survive
- Results
    - 75 surviving creatures after day 2
    - 361 surviving creatures after day 10
    - 725 surviving creatures after day 50
    - 860 surviving creatures after day 100 (final day of sim)

## 10/23/26
Today I worked on adding basic brain wiring
Creatures can now
- See nearby tiles
- Hear each tile within one orthoganal direction
- Know global pos
- See time of day
- Get a random output
- Move to any nearby tile (includes diagonals)
- Make a sound

Creatures currently have a brain with 16 internal neurons and one layer (customizable by variable)
Creatures can recieve input and give output during a second
No evolution yet, but that's my goal for next week

## 9/25/26
Today I added sound visualization
- emitSound() function
- uses additive blending on squares with more than one color

I also added dummy variables for the brain wiring of a creature
