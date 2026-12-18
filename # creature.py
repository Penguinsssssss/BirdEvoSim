# creature

import random
import numpy as np
import copy
import json
import os
import math
import time

# eleveinburg marquardt

NAME = "Locate Point Tournament 8 (vector and temp 0.02)"
CURRENTGENERATION = 0
OUTPUT_PATH = f"c:/users/benja/birdevosimdays/{NAME}"

EPISODES = -1 # -1 FOR ENDLESS
POPULATION = 100
SURVIVAL_WIDTH = 8  # Survival bands at both horizontal edges, excluding the boundary cells
BMX, BMY = 64, 64

MUTATIONRATE = 0.2
MUTATIONSTRENGTH = 0.2
ELITES = 2
TOURNAMENT_SIZE = 4

BRAINLAYERS = 1
LAYERSIZE = 16

SOFTMAX_TEMP = 0.02

# Rewards use Manhattan distance, so every legal step is unambiguously
# closer to or farther from the destination.
CLOSER_REWARD = 1.0
FARTHER_PENALTY = 1.0
BLOCKED_PENALTY = 0
TARGET_FIRST_REWARD = 200.0
TARGET_HOLD_REWARD = 10.20
FINAL_DISTANCE_REWARD = 1000.0

def htr(hex):
    hex = hex.lstrip('#')
    return tuple(int(hex[i:i+2], 16) for i in (0, 2, 4))

def rtx(rgb):
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"

#def sig(input): return 1 / (1 + np.exp(-input)) # sigmoid function
def sig(input): return np.tanh(input)

def tournamentSelect(creatures, scores, size=4):
    candidates = random.sample(
        range(len(creatures)), size
    )

    winner = max(
        candidates,
        key=lambda i: scores[i]
    )

    return creatures[winner]

WORST_TRIAL_WEIGHT = 0.30
WORST_TRIAL_FRACTION = 0.25

def aggregateFitness(trials, worstWeight=WORST_TRIAL_WEIGHT, worstFraction=WORST_TRIAL_FRACTION):
    ordered = sorted(trials)

    count = max(1, math.ceil(len(trials) * worstFraction))

    average = sum(trials) / len(trials)
    worstAverage = sum(ordered[:count]) / count

    return (
        (1 - worstWeight) * average +
        worstWeight * worstAverage
    )

class Birdid:

    def __init__(self):
        self.bid = 0

BIRDID = Birdid()

class Daylogger:

    def __init__(self):

        self.day = {
            "simulation": NAME,
            "generation": CURRENTGENERATION,
            "environment": None,
            "bmxbmy": [BMX, BMY],
            "birds": [],
            "birdtimeline": {},
            "length": 0
        }

    def recieveGen(self, gen, ex, ey):
        self.day = {
            "simulation": NAME,
            "generation": gen,
            "environment": None,
            "bmxbmy": [BMX, BMY],
            "endposx": ex,
            "endposy": ey,
            "birds": [],
            "birdtimeline": {},
            "length": 0
        }

    def storeBirds(self, birds):
        for i in birds:
            d = {}
            d["id"] = i.id
            d["brainparams"] = [i.brainlayers, i.layersize]
            d["brain"] = i.brain
            d["spos"] = i.pos.copy()
            self.day["birds"].append(d)

    def appendTurn(self, second, birdid, motion):
        tick = self.day["birdtimeline"].setdefault(f"time{second}", {})
        key = str(birdid)
        previous = tick.get(key, [0, 0])
        tick[key] = [previous[0] + motion[0], previous[1] + motion[1]]
        self.day["length"] = max(self.day["length"], second + 1)

    def saveDay(self, path, moon):
        os.makedirs(path, exist_ok=True)

        with open(f"{path}/moon{moon}.bird", "w", encoding="utf-8") as file:
            json.dump(self.day, file, separators=(",", ":"))

DAYLOGGER = Daylogger()

class Bird:

    def __init__(self, board, pos, brain=None):
        self.board = board

        self.id = BIRDID.bid
        BIRDID.bid += 1

        self.pos = list(pos)
        self.movement_score = 0.0
        self.reached_target = False

        self.visionRadius = 5

        self.r = 30
        self.g = 80
        self.b = 175

        if brain is None:

            self.brainlayers = BRAINLAYERS
            self.layersize = LAYERSIZE

            self.brain = [] # [(weights), (biases)]
            self.createBrain(2, 5)

        else:

            self.brainlayers = brain[0]
            self.layersize = brain[1]
            self.brain = brain[2]

    def returnRandomPos(self):
        #return [random.randint(28, 36), random.randint(28, 36)]
        return [random.randint(0, self.board.sx - 1), random.randint(0, self.board.sy - 1)]

    def scatter(self):
        self.pos = self.returnRandomPos()

    def clone(self, mutationRate=MUTATIONRATE, mutationStrength=MUTATIONSTRENGTH):
        brain = copy.deepcopy(self.brain)
        for weights, biases in brain:
            for neuron in range(len(weights)):
                for w in range(len(weights[neuron])):
                    if random.random() < mutationRate:
                        weights[neuron][w] += random.gauss(0, mutationStrength)

                if random.random() < mutationRate:
                    biases[neuron] += random.gauss(0, mutationStrength)
        
        b = Bird(
            self.board,
            self.returnRandomPos(),
            [self.brainlayers, self.layersize, brain]
        )
        return b

    def createBrain(self, inputSize, outputSize):
        self.brain = []

        sizes = ([inputSize] + [self.layersize] * self.brainlayers + [outputSize])

        for i in range(len(sizes) - 1):
            weights = []
            biases = []

            for neuron in range(sizes[i + 1]):
                neuronWeights = [
                    random.uniform(-0.5, 0.5)
                    for _ in range(sizes[i])
                ]

                weights.append(neuronWeights)
                biases.append(random.uniform(-0.5, 0.5))

            self.brain.append((weights, biases))

    def act(self):
        x, y = self.returnPos()
        tx, ty = self.board.ex, self.board.ey

        # Already at the destination: don't wander away. Reaching it early
        # earns more reward from the remaining ticks.
        if (x, y) == (tx, ty):
            self.movement_score += TARGET_HOLD_REWARD
            return

        dx = tx - x
        dy = ty - y

        distance = abs(dx) + abs(dy)

        inputs = [
            dx / max(1, distance),
            dy / max(1, distance)
        ]

        outputs = self.forward(inputs)
        directions = ([0, 1], [0, -1], [-1, 0], [1, 0], [0, 0])

        # Always attempt a direction rather than requiring output > 0.5.
        # At a world boundary, an invalid attempted step is penalized.
        best = self.selectAction(outputs, temperature=0.02)
        self.move(directions[best])

    def selectAction(self, outputs, temperature=SOFTMAX_TEMP):
        outputs = np.asarray(outputs, dtype=float)

        if temperature <= 0:
            return int(np.argmax(outputs))

        logits = (outputs - np.max(outputs)) / temperature
        weights = np.exp(logits)

        return random.choices(
            range(len(outputs)),
            weights=weights,
            k=1
        )[0]

    def forwardLayer(self, inputs, weights, biases, linear=False):
        outputs = []

        for neuronWeights, bias in zip(weights, biases):
            total = bias

            for inp, weight in zip(inputs, neuronWeights):
                total += inp * weight

            output = total if linear else sig(total)
            outputs.append(output)

        return outputs

    def forward(self, inputs):
        for i, (weights, biases) in enumerate(self.brain):

            isOutputLayer = i == len(self.brain) - 1

            inputs = self.forwardLayer(
                inputs,
                weights,
                biases,
                linear=isOutputLayer
            )

        return inputs

    def returnVision(self):
        vision = {}

        for dx in range(-self.visionRadius, self.visionRadius + 1):
            for dy in range(-self.visionRadius, self.visionRadius + 1):

                if abs(dx) + abs(dy) > self.visionRadius:
                    continue

                x = self.pos[0] + dx
                y = self.pos[1] + dy

                if 0 <= x < self.board.sx and 0 <= y < self.board.sy:
                    vision[(x, y)] = self.board.board[x][y]

        return vision

    def returnSound(self):
        sounds = []

        for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
            x = self.pos[0] + dx
            y = self.pos[1] + dy

            if 0 <= x < self.board.sx and 0 <= y < self.board.sy:
                sounds.append(self.board.sounds[x][y])
            else:
                sounds.append((0, 0, 0))

        return sounds

    def returnTime(self):
        return self.board.time

    def returnRandom(self):
        return random.random()

    def returnPos(self):
        return self.pos

    def move(self, direction):
        old_x, old_y = self.pos
        tx, ty = self.board.ex, self.board.ey
        before = abs(old_x - tx) + abs(old_y - ty)

        nx = max(0, min(old_x + direction[0], self.board.sx - 1))
        ny = max(0, min(old_y + direction[1], self.board.sy - 1))
        after = abs(nx - tx) + abs(ny - ty)
        self.pos = [nx, ny]

        if (nx, ny) == (old_x, old_y):
            self.movement_score -= BLOCKED_PENALTY
        elif after < before:
            self.movement_score += CLOSER_REWARD
        else:
            self.movement_score -= FARTHER_PENALTY

        if (nx, ny) == (tx, ty) and not self.reached_target:
            self.reached_target = True
            self.movement_score += TARGET_FIRST_REWARD

        actual = [nx - old_x, ny - old_y]
        if actual != [0, 0]:
            DAYLOGGER.appendTurn(self.returnTime(), self.id, actual)

    def setR(self, val): self.r = val
    def setG(self, val): self.g = val
    def setB(self, val): self.b = val
    def chirp(self): self.board.addSound(self.pos, (self.r, self.g, self.b))

    def calculateFitness(self, ex, ey):
        distance = abs(self.pos[0] - ex) + abs(self.pos[1] - ey)
        # Signed shaping cannot be exploited by moving back and forth:
        # one step closer (+1) followed by one farther (-1) nets zero.
        return self.movement_score + FINAL_DISTANCE_REWARD / (1 + distance)

class Board:

    def __init__(self):
        self.sx = 64
        self.sy = 64
        self.daylength = 100
        self.moon = 0

        # self.reset()

    def reset(self):
        self.board = []
        for i in range(self.sx):
            row = []
            for j in range(self.sy):
                row.append(random.choice([None, None, None, None, None, None, None, None, None, None, None, None, None, None, None, None, 0.0, 0.5, 1.0]))
            self.board.append(row)
        self.sounds = []
        for i in range(self.sx):
            row = []
            for j in range(self.sy):
                r = int(min((i+1)/(j+1) * 255, 255))
                g = int(min((i+j)/2 * 4, 255))
                b = int(min((j+1)/(i+1) * 255, 255))
                row.append((r, g, b))
            self.sounds.append(row)
        self.time = 0

        def addSound(self, totalsounds, pos, hex, volume):
            sounds = []
            r, g, b = htr(hex)

            sounds.append((pos, (r, g, b)))

            for i in range(1, volume + 1):

                strength = (volume - i) / volume
                color = (
                    r * strength,
                    g * strength,
                    b * strength
                )

                # tr -> tl
                for j in range(i):
                    x = i - j
                    y = -j
                    sounds.append(((pos[0] + x, pos[1] + y), color))

                # tl -> bl
                for j in range(i):
                    x = -j
                    y = -i + j
                    sounds.append(((pos[0] + x, pos[1] + y), color))

                # bl -> br
                for j in range(i):
                    x = -i + j
                    y = j
                    sounds.append(((pos[0] + x, pos[1] + y), color))

                # br -> tr
                for j in range(i):
                    x = j
                    y = i - j
                    sounds.append(((pos[0] + x, pos[1] + y), color))

            for i in sounds:
                pos, color = i
                totalsounds.setdefault(pos, []).append(color)

            return totalsounds

    def survivalBounds(self, moon):
        # Keep coordinate 0 and sx-1 outside the survival bands.
        width = min(SURVIVAL_WIDTH, max(1, (self.sx - 1) // 2))
        if moon == 0:
            return 0, width - 1 if width > 1 else 1
        return self.sx - width, self.sx - 1

    def victoryCondition(self, creatures):
        left, right = self.survivalBounds(self.moon)
        return [c for c in creatures if left <= c.pos[0] <= right]

def main():

    # create initial generation
    b = Board()
    creatures = []
    for _ in range(POPULATION): creatures.append(Bird(b, [random.randint(0, b.sx - 1), random.randint(0, b.sy - 1)]))

    # over number of episodes
    e = 0
    
    while e != EPISODES:

        e += 1

        fitness = {c.id: [] for c in creatures}

        half = int((b.sx - 1) / 2)
        end = int(b.sx - 1)
        scenarios = [
            (random.randint(0, end), random.randint(0, end)),
            (random.randint(half, end), random.randint(0, half)),
            (random.randint(half, end), random.randint(0, half)),
            (random.randint(half, end), random.randint(half, end)),
            (random.randint(half, end), random.randint(half, end)),
            (random.randint(0, half), random.randint(0, half)),
            (random.randint(0, half), random.randint(0, half)),
            (random.randint(0, half), random.randint(half, end)),
            (random.randint(0, half), random.randint(half, end)),
        ]

        for m, spawn in enumerate(scenarios):
            # reset day
            b.reset()
            
            for c in creatures:
                c.pos = list(spawn)
                c.movement_score = 0.0
                c.reached_target = False
            ex, ey = 32, 32
            b.ex, b.ey = ex, ey
            DAYLOGGER.recieveGen(e, ex, ey)
            DAYLOGGER.storeBirds(creatures)

            # run day
            for t in range(b.daylength):

                # creatures act
                for c in creatures: c.act()
                b.time += 1

            for c in creatures: fitness[c.id].append(c.calculateFitness(ex, ey))

            DAYLOGGER.day["length"] = b.time
            DAYLOGGER.saveDay(f"{OUTPUT_PATH}/{DAYLOGGER.day["generation"]}", m)
            #print(f"{OUTPUT_PATH}/{DAYLOGGER.day["generation"]}/moon{m}.bird")

        # Calculate a raw score from the three trials, then shift all
        # selection weights above zero (roulette selection needs >= 0).
        scores = [
            aggregateFitness(fitness[c.id])
            for c in creatures
        ]
        minimum = min(scores)
        weights = [max(0.01, score - minimum + 1.0) for score in scores]
        reached = sum(1 for c in creatures if c.reached_target)

        print(f"{e}: mean={sum(scores)/len(scores):.3f} "
              f"best={max(scores):.3f} last_trial_reached={reached}/{len(creatures)}",
              flush=True)

        # Preserve a few of the top-performing brains without mutation.
        elite_indices = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:ELITES]
        nc = [Bird(b, creatures[i].returnRandomPos(),
                   [creatures[i].brainlayers, creatures[i].layersize,
                    copy.deepcopy(creatures[i].brain)]) for i in elite_indices]

        while len(nc) < POPULATION:
            parent = tournamentSelect(
                creatures, scores, TOURNAMENT_SIZE
            )
            nc.append(parent.clone())

        creatures = nc

        

if __name__ == "__main__":
    main()