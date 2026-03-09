#include <iostream>
using namespace std;

// @component start: vector
int MAX_SIZE = 5;

class dArray
{
private:
    string *arr;
    int size;

public:
    dArray()
    {
        arr = new string[MAX_SIZE];
        size = 0;
    }
    bool isEmpty() // can make const
    {
        return size==0;
    }
    string operator[](int i){
        if(i < size){
            return arr[i];
        }
        else{
            return "\0";
        }
    }
    void append(string val) // can throw err if size can't be increased anymore (size is at max int)
    {
        if (size % MAX_SIZE == 0)
        {            
            string *nn = new string[size + MAX_SIZE];
            for (int i = 0; i < size; i++)
            {
                nn[i] = arr[i];
            }
            arr = nn;
        }
        arr[size] = val;
        size++;
    }
    void deleteAt(int index)
    {
        if(!isEmpty()){
            for(int i = index;i < size-1;i++){
                swap(arr[i],arr[i+1]);
            }
            size--;
        }
        
    }

    string elementAt(int index) // can use operator[] for indexing // can make const
    {
        if (index < size && index > -1)
        {
            return arr[index];
        }
        else
        {
            return "";
        }
    }
    int length() // can make const
    {
        return size;
    }
    void print() // can make const
    {
        if (isEmpty())
        {
            cout << "can't print. vector is empty" << endl;
        }
        for (int i = 0; i < size - 1; i++)
        {
            cout << arr[i] << ", ";
        }
        cout << arr[size - 1] << endl;
    }
};
// @component end: vector