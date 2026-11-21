# creature

import random
import numpy as np
import copy
import json
import os
import math
import time

NAME = f"Eastwest sentinel"
CURRENTGENERATION = 0
OUTPUT_PATH = f"c:/users/benja/birdevosimdays/{NAME}"

EPISODES = -1
POPULATION = 250
SURVIVAL_WIDTH = 8  # Survival bands at both horizontal edges, excluding the boundary cells
BMX, BMY = 64, 64

def htr(hex):
    hex = hex.lstrip('#')
    return tuple(int(hex[i:i+2], 16) for i in (0, 2, 4))

def rtx(rgb):
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"

def sig(input): return 1 / (1 + np.exp(-input)) # sigmoid function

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

    def recieveGen(self, gen):
        self.day = {
            "simulation": NAME,
            "generation": gen,
            "environment": None,
            "bmxbmy": [BMX, BMY],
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
            json.dump(self.day, file, indent=4)

DAYLOGGER = Daylogger()

class Creature:

    def __init__(self, board, pos, brain=None):
        self.board = board

        self.id = BIRDID.bid
        BIRDID.bid += 1

        self.pos = list(pos)

        self.visionRadius = 5

        self.r = 30
        self.g = 80
        self.b = 175

        if brain is None:

            self.brainlayers = 1
            self.layersize = 16

            self.brain = [] # [(weights), (biases)]
            self.createBrain(5, 4)

        else:

            self.brainlayers = brain[0]
            self.layersize = brain[1]
            self.brain = brain[2]

    def returnRandomPos(self):
        #return [random.randint(28, 36), random.randint(28, 36)]
        return [random.randint(0, self.board.sx - 1), random.randint(0, self.board.sy - 1)]

    def scatter(self):
        self.pos = self.returnRandomPos()

    def clone(self, mutationRate=0.1, mutationStrength=0.1):
        brain = copy.deepcopy(self.brain)
        for weights, biases in brain:
            for neuron in range(len(weights)):
                for w in range(len(weights[neuron])):
                    if random.random() < mutationRate:
                        weights[neuron][w] += random.gauss(0, mutationStrength)

                if random.random() < mutationRate:
                    biases[neuron] += random.gauss(0, mutationStrength)
        
        c = Creature(
            self.board,
            self.returnRandomPos(),
            [self.brainlayers, self.layersize, brain]
        )
        return c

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

        inputs = [
            2 * x / max(1, self.board.sx - 1) - 1,
            2 * y / max(1, self.board.sy - 1) - 1,
            self.returnTime() / self.board.daylength,
            1 if self.board.moon == 0 else 0,
            1 if self.board.moon == 1 else 0
        ]

        outputs = self.forward(inputs)
        directions = [
            [0, 1],
            [0, -1],
            [-1, 0],
            [1, 0]
        ]

        best = np.argmax(outputs)

        if outputs[best] > 0.5:
            self.move(directions[best])

    def forwardLayer(self, inputs, weights, biases):
        outputs = []

        for neuronWeights, bias in zip(weights, biases):
            total = bias

            for inp, weight in zip(inputs, neuronWeights):
                total += inp * weight

            output = sig(total)
            outputs.append(output)

        return outputs

    def forward(self, inputs):
        for weights, biases in self.brain:
            inputs = self.forwardLayer(inputs, weights, biases)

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

    def move(self, dir):  # dir = [0, 1]
        old_x, old_y = self.pos
        self.pos[0] = max(0, min(old_x + dir[0], self.board.sx - 1))
        self.pos[1] = max(0, min(old_y + dir[1], self.board.sy - 1))
        actual = [self.pos[0] - old_x, self.pos[1] - old_y]
        if actual != [0, 0]:
            DAYLOGGER.appendTurn(self.returnTime(), self.id, actual)

    def setR(self, val): self.r = val
    def setG(self, val): self.g = val
    def setB(self, val): self.b = val
    def chirp(self): self.board.addSound(self.pos, (self.r, self.g, self.b))

    def calculateFitness(self, moon):
        x = self.pos[0]
        left, right = self.board.survivalBounds(moon)
        survived = left <= x <= right

        distance = max(left - x, 0, x - right)
        progress = 1 - distance / max(1, self.board.sx - 1)

        # return 0.1 + progress * progress + (5 if survived else 0)
        return 1000 if survived else progress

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

    def addSound(self, pos, rgb):
        pass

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
    for _ in range(POPULATION): creatures.append(Creature(b, [random.randint(0, b.sx - 1), random.randint(0, b.sy - 1)]))

    # over number of episodes
    e = 0
    
    while e != EPISODES:

        e += 1

        fitness = {c.id: [] for c in creatures}

        for m in [0, 1]:
            # reset day
            b.reset()
            b.moon = m
            
            # spos = [random.randint(28, 36), random.randint(28, 36)]
            for c in creatures: c.scatter()
            DAYLOGGER.recieveGen(e)
            DAYLOGGER.storeBirds(creatures)

            # run day
            for t in range(b.daylength):

                # creatures act
                for c in creatures: c.act()
                b.time += 1

            for c in creatures: fitness[c.id].append(c.calculateFitness(m))

            DAYLOGGER.day["length"] = b.time
            DAYLOGGER.saveDay(f"{OUTPUT_PATH}/{DAYLOGGER.day["generation"]}", m)
            #print(f"{OUTPUT_PATH}/{DAYLOGGER.day["generation"]}/moon{m}.bird")

        # repopulate
        nc = []

        weights = [
            min(fitness[c.id][0], fitness[c.id][1])
            for c in creatures
        ]

        print(f"{DAYLOGGER.day["generation"]}: {sum(weights) / len(weights)}")

        while len(nc) < POPULATION:
            parent = random.choices(creatures, weights=weights, k=1)[0]
            nc.append(parent.clone())

        creatures = nc.copy()

if __name__ == "__main__":
    main()